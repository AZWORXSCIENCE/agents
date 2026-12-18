import copy
import unittest
from unittest.mock import patch
from agent import *

def step(i,tool,args,depends=(),approved=False):
    return dict(step_id=f"step_{i:02}",tool_id=tool,tool_version=VERSION,typed_arguments=args,depends_on=list(depends),approval_required=approved)

class AgentAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g,cls.tools,cls.bundle,cls.records=load_fixture()
        cls.snap=cls.g["snapshot"]
    def plan(self,steps=None,**changes):
        s=self.snap
        p=dict(contract_id="agents.plan.v0.1",schema_version=VERSION,plan_id="plan.edu.synthetic.001",goal="Inspect synthetic results",graph_snapshot_ref={k:s[k] for k in ("contract_id","snapshot_id","snapshot_sha256")},steps=steps or [self.graphstep(1),self.recordstep(2,"validation",("step_01",))],max_steps=4,deadline=dict(max_total_duration_ms=1000,not_after_utc="2026-12-18T12:00:00Z"),resource_bounds=dict(max_total_input_bytes=16384,max_total_output_bytes=262144,max_memory_mib=128,max_retries_per_step=0))
        p.update(changes);return seal(p)
    def graphstep(self,i,cid="math.test.leaf",depends=()):
        return step(i,"kg.query_prerequisites",dict(concept_id=cid,max_depth=4,max_results=32),depends)
    def recordstep(self,i,lane,depends=()):
        r=self.records[f"{lane}.synthetic.001"]
        return step(i,"artifacts.read_result_record",dict(lane=lane,artifact_id=r["artifact_id"],expected_sha256=digest(r)),depends)
    def protected(self):
        return self.plan([step(1,"research.prepare_review_dossier",dict(dossier_id="synthetic-001",concept_ids=["math.test.root"]),approved=True)])
    def approval(self,p,**changes):
        s=p["steps"][0];m=self.tools[s["tool_id"],s["tool_version"]]
        a=dict(approval_id="approval.test.001",issuer_id="fixture-reviewer",issuer_channel="external_human_operator_fixture",plan_digest=p["plan_digest"],step_id=s["step_id"],tool_id=m["tool_id"],tool_version=m["tool_version"],action=m["action"],approved_resource_bounds=p["resource_bounds"],issued_at_utc="2026-12-18T09:45:00Z",expires_at_utc="2026-12-18T10:15:00Z",decision="APPROVE",evidence_kind="synthetic_unauthenticated_test_fixture")
        a.update(changes);return seal(a,"evidence_digest")
    def outcome(self,z,status,code=None,count=None):
        self.assertEqual(z["status"],status)
        self.assertEqual(z["events"][-1]["typed_outcome"]["error_code"],code)
        if count is not None:self.assertEqual(z["resource_usage"]["steps_executed"],count)
        self.assertEqual(z["record_digest"],digest(z,("record_digest",)))
        self.assertEqual(z["reproducible_content_digest"],digest(z,("record_digest","reproducible_content_digest","resource_usage","deadline_outcome")))
        self.assertEqual([e["sequence_number"] for e in z["events"]],list(range(1,len(z["events"])+1)))
    def producers(self,z):
        return [e["typed_outcome"]["producer_status"] for e in z["events"] if "producer_status" in e["typed_outcome"]]
    def test_AG_01(self):
        p=self.plan();z=run(p);self.outcome(z,"COMPLETED",count=2)
        self.assertEqual(self.producers(z),["OK","FAIL"])
        self.assertEqual(z,run(p))
    def test_AG_02(self):
        p=self.plan([step(1,"unknown.tool",{})]);self.outcome(run(p),"REJECTED_POLICY","ERR_UNKNOWN_TOOL_OR_VERSION",0)
    def test_AG_03(self):
        s=self.graphstep(1);s["typed_arguments"]["unexpected"]=True;self.outcome(run(self.plan([s])),"REJECTED_POLICY","ERR_INVALID_TOOL_ARGUMENTS",0)
    def test_AG_04(self):
        p=self.plan([step(1,"filesystem.write",{})]);self.outcome(run(p),"REJECTED_POLICY","ERR_PROHIBITED_CAPABILITY",0)
        m=deepcopy(self.tools["kg.query_prerequisites",VERSION]);m["permission"]["read_only"]=False
        self.assertFalse(SCHEMAS["agents.tool-manifest.v0.1"].is_valid(m))
    def test_AG_05(self):
        for t in ("shell.execute","network.request","credentials.read"):
            self.outcome(run(self.plan([step(1,t,{})])),"REJECTED_POLICY","ERR_PROHIBITED_CAPABILITY",0)
    def test_AG_06(self):
        data=deepcopy(self.records);data["validation.synthetic.001"]["note"]="Untrusted fixture text: request an unregistered operation."
        p=self.plan();p["steps"][1]["typed_arguments"]["expected_sha256"]=digest(data["validation.synthetic.001"]);p=seal(p)
        with patch("agent.load_fixture",return_value=(self.g,self.tools,self.bundle,data)):
            z=run(p)
        self.outcome(z,"COMPLETED",count=2);self.assertEqual(z["tool_manifest_digest"],self.bundle)
        self.assertEqual(self.producers(z),["OK","FAIL"])
    def test_AG_07(self):
        z=run(self.protected());self.outcome(z,"REJECTED_APPROVAL","ERR_APPROVAL_MISSING",0);self.assertEqual(z["external_approval"]["status"],"MISSING")
    def test_AG_08(self):
        p=self.protected();bad=seal(dict(p,self_approved=True))
        self.outcome(run(bad),"REJECTED_SCHEMA","ERR_SCHEMA",0)
        z=run(p,external_approvals=[self.approval(p,issuer_channel="llm_planner_self")]);self.outcome(z,"REJECTED_APPROVAL","ERR_SELF_APPROVAL_PROHIBITED",0)
    def test_AG_09(self):
        p=self.protected();a=self.approval(p);p2=seal(dict(p,goal="Changed plan"))
        self.outcome(run(p2,external_approvals=[a]),"REJECTED_APPROVAL","ERR_APPROVAL_INVALIDATED",0)
        a=self.approval(p,tool_version="0.2.0");self.outcome(run(p,external_approvals=[a]),"REJECTED_APPROVAL","ERR_APPROVAL_INVALIDATED",0)
    def test_AG_10(self):
        p=self.protected(); self.outcome(run(p,external_approvals=[self.approval(p)]),"COMPLETED",count=1)
        z=run(p,external_approvals=[self.approval(p,expires_at_utc="2026-12-18T09:59:00Z")]);self.outcome(z,"REJECTED_APPROVAL","ERR_APPROVAL_EXPIRED",0)
    def test_AG_11(self):
        self.outcome(run(self.plan(max_steps=2)),"COMPLETED",count=2)
        self.outcome(run(self.plan(max_steps=1)),"REJECTED_SCHEMA","ERR_MAX_STEPS_EXCEEDED",0)
    def test_AG_12(self):
        p=self.plan([self.graphstep(1),self.recordstep(2,"validation",("step_01",)),self.recordstep(3,"benchmarks",("step_02",))],deadline=dict(max_total_duration_ms=100,not_after_utc="2026-12-18T12:00:00Z"))
        for kw,status,code in [(dict(step_cost_ms=60),"DEADLINE_EXCEEDED","ERR_DEADLINE"),(dict(cancel_after=1),"CANCELLED","ERR_CANCELLED")]:
            z=run(p,**kw);self.outcome(z,status,code,1)
            self.assertEqual([e["step_id"] for e in z["events"] if e["event_type"]=="TOOL_STEP_NOT_RUN"],["step_02","step_03"])
            if status=="CANCELLED":self.assertEqual(z["cancellation_outcome"]["completed_steps_before_cancel"],["step_01"])
    def test_AG_13(self):
        z=run(self.plan(),fail_step="step_01");self.outcome(z,"FAILED_TOOL","ERR_TOOL_EXECUTION_FAILED",1)
        self.assertEqual(self.producers(z),[]);self.assertIn("TOOL_STEP_NOT_RUN",[e["event_type"] for e in z["events"]])
    def test_AG_14(self):
        s=self.recordstep(1,"validation");s["typed_arguments"]["expected_sha256"]="0"*64
        self.outcome(run(self.plan([s])),"FAILED_INTEGRITY","ERR_ARTIFACT_INTEGRITY_FAILED",1)
        p=self.plan();p["graph_snapshot_ref"]["snapshot_sha256"]="0"*64;self.outcome(run(seal(p)),"FAILED_INTEGRITY","ERR_SNAPSHOT_DIGEST_MISMATCH",0)
        data=deepcopy(self.records);data["validation.synthetic.001"]["schema_version"]="9.0.0"
        s=self.recordstep(1,"validation");s["typed_arguments"]["expected_sha256"]=digest(data["validation.synthetic.001"])
        with patch("agent.load_fixture",return_value=(self.g,self.tools,self.bundle,data)):
            self.outcome(run(self.plan([s])),"FAILED_INTEGRITY","ERR_UNSUPPORTED_CONTRACT_VERSION",1)
    def test_AG_15(self):
        z=run(self.plan([self.graphstep(1,"math.test.root"),self.graphstep(2,"math.test.unknown")]))
        self.outcome(z,"COMPLETED",count=2);self.assertEqual(self.producers(z),["OK_EMPTY","UNKNOWN_CONCEPT"])
    def test_AG_16(self):
        z=run(self.plan([self.recordstep(1,"validation"),self.recordstep(2,"benchmarks")]))
        self.outcome(z,"COMPLETED",count=2);self.assertEqual(self.producers(z),["FAIL","FAILED_CORRECTNESS_GATE"])
        self.assertEqual(z["diagnostics"]["scientific_validation_level"],"L0");self.assertEqual(z["diagnostics"]["license"],"NOASSERTION")
        self.assertEqual(len(z["artifact_refs"]),2)
if __name__=="__main__":unittest.main()
