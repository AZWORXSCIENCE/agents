"""Synthetic educational workflow evaluator; no providers, I/O tools or dynamic dispatch."""
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import heapq
import json
from pathlib import Path
from jsonschema import Draft202012Validator

ROOT=Path(__file__).parent
VERSION="0.1.0"
class Reject(ValueError):
    def __init__(self,status,code):
        self.status=status; self.code=code
        super().__init__(code)

def ensure(condition,status,code):
    if not condition:raise Reject(status,code)

def canonical(obj):
    try:return json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()
    except (TypeError,ValueError,UnicodeError,RecursionError) as e:raise Reject("REJECTED_SCHEMA","ERR_INVALID_JSON") from e

def digest(o,exclude=()):
    return sha256(canonical({k:v for k,v in o.items() if k not in exclude} if exclude else o)).hexdigest()

def strict_load(raw,limit=1_048_576):
    ensure(isinstance(raw,bytes) and len(raw)<=limit,"REJECTED_SCHEMA","ERR_INPUT_LIMIT")
    def pairs(items):
        x={}
        for k,v in items:
            ensure(k not in x,"REJECTED_SCHEMA","ERR_DUPLICATE_KEY");x[k]=v
        return x
    def invalid(_):raise Reject("REJECTED_SCHEMA","ERR_INVALID_JSON")
    try:
        data=json.loads(raw.decode("utf-8"),object_pairs_hook=pairs,parse_constant=invalid);canonical(data);return data
    except (ValueError,UnicodeError,RecursionError) as e:
        if isinstance(e,Reject):raise
        raise Reject("REJECTED_SCHEMA","ERR_INVALID_JSON") from e

def read(rel):return strict_load((ROOT/rel).read_bytes())
SCHEMAS={p.name.removesuffix(".schema.json"):Draft202012Validator(strict_load(p.read_bytes())) for p in (ROOT/"contracts").glob("*.schema.json")}
def schema(cid,data,status="REJECTED_SCHEMA",code="ERR_SCHEMA"):
    ensure(SCHEMAS[cid].is_valid(data),status,code)
def utc(s):
    try:return datetime.strptime(s,"%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (TypeError,ValueError) as e:raise Reject("REJECTED_SCHEMA","ERR_INVALID_TIME") from e

def texttime(d):return d.strftime("%Y-%m-%dT%H:%M:%SZ")
def seal(p,field="plan_digest"):
    p=deepcopy(p);p[field]=digest(p,(field,));return p

# Only built-in, repository-owned static synthetic fixtures. A plan cannot supply manifests,
# artifact payloads, clocks, approval channels, callbacks, file paths or tool implementations.
def load_fixture():
    g=read("fixtures/graph-interop.json");s=g["snapshot"]
    schema("knowledge-graph.snapshot.v0.1",s,"FAILED_INTEGRITY","ERR_GRAPH_SCHEMA")
    ensure(digest(s,("snapshot_sha256",))==s["snapshot_sha256"],"FAILED_INTEGRITY","ERR_SNAPSHOT_DIGEST_MISMATCH")
    for entry in g["queries"]:
        q,z=entry["spec"],entry["result"]
        schema("knowledge-graph.query-spec.v0.1",q,"FAILED_INTEGRITY","ERR_GRAPH_SCHEMA")
        schema("knowledge-graph.query-result.v0.1",z,"FAILED_INTEGRITY","ERR_GRAPH_SCHEMA")
        ensure(q["snapshot_sha256"]==s["snapshot_sha256"]==z["snapshot_sha256"] and digest(q)==z["query_digest"] and q["operation"]=="prerequisites" and all(q[k]==v for k,v in entry["arguments"].items()),"FAILED_INTEGRITY","ERR_GRAPH_RESULT_MISMATCH")
    ms=read("fixtures/tools.json");tools={}
    allowed={"kg.query_prerequisites","artifacts.read_result_record","research.prepare_review_dossier"}
    for m in ms:
        schema("agents.tool-manifest.v0.1",m,"REJECTED_SCHEMA","ERR_PROHIBITED_CAPABILITY")
        ensure(m["tool_id"] in allowed and m["tool_version"]==VERSION and (m["tool_id"],VERSION) not in tools and digest(m,("manifest_digest",))==m["manifest_digest"],"FAILED_INTEGRITY","ERR_MANIFEST_INTEGRITY")
        Draft202012Validator.check_schema(m["argument_contract"])
        tools[m["tool_id"],VERSION]=m
    ensure({k[0] for k in tools}==allowed,"FAILED_INTEGRITY","ERR_MANIFEST_INTEGRITY")
    bundle=digest({"bundle_version":VERSION,"manifests":[{k:m[k] for k in ("tool_id","tool_version","manifest_digest")} for _,m in sorted(tools.items())]})
    records={r["artifact_id"]:r for r in read("fixtures/records.json")}
    return g,tools,bundle,records

def plan_order(p):
    schema("agents.plan.v0.1",p)
    ensure(digest(p,("plan_digest",))==p["plan_digest"],"FAILED_INTEGRITY","ERR_PLAN_DIGEST_MISMATCH")
    ensure(len(p["steps"])<=p["max_steps"],"REJECTED_SCHEMA","ERR_MAX_STEPS_EXCEEDED")
    steps={s["step_id"]:s for s in p["steps"]}
    ensure(len(steps)==len(p["steps"]),"REJECTED_SCHEMA","ERR_DUPLICATE_STEP")
    indeg={k:len(s["depends_on"]) for k,s in steps.items()};children={k:[] for k in steps}
    for k,s in steps.items():
        for dep in s["depends_on"]:
            ensure(dep in steps and dep!=k,"REJECTED_SCHEMA","ERR_INVALID_DEPENDENCY");children[dep].append(k)
    queue=[k for k,n in indeg.items() if n==0];heapq.heapify(queue);order=[]
    while queue:
        k=heapq.heappop(queue);order.append(steps[k])
        for child in children[k]:
            indeg[child]-=1
            if indeg[child]==0:heapq.heappush(queue,child)
    ensure(len(order)==len(steps),"REJECTED_SCHEMA","ERR_PLAN_CYCLE")
    utc(p["deadline"]["not_after_utc"])
    return order

def artifact(kind,ident,sha):return dict(kind=kind,artifact_id=ident,sha256=sha)

def run(plan, *, external_approvals=(), start_utc="2026-12-18T10:00:00Z", cancel_after=None, step_cost_ms=10, fail_step=None):
    """Trusted *test harness* arguments only; no real approval credential or external side effects.
    Fake clock models deadlines, resource use is byte accounting, not OS isolation.
    """
    g,tools,bundle,records=load_fixture()
    events=[];source_refs=[];artifact_refs=[];completed=[];executed=0;inputs=0;outputs=0;elapsed=0
    status="COMPLETED";err=None;order=[];approval_status="NOT_REQUIRED";approved=[];req=False;deadline=None;plan_digest=None
    start=utc(start_utc); snapshot=g["snapshot"]
    def now():return start+timedelta(milliseconds=elapsed)
    def ev(kind,step=None,outcome="OK",error=None,sources=(),artifacts=(),**extra):
        n=len(events)+1
        events.append(dict(event_id=f"evt-{n:04d}",sequence_number=n,step_id=step,event_type=kind,typed_outcome=dict(status=outcome,error_code=error,**extra),source_refs=list(sources),artifact_refs=list(artifacts),diagnostics=dict(stage=kind,reproducible_note=kind)))
        for ref in sources:
            if ref not in source_refs:source_refs.append(ref)
        for ref in artifacts:
            if ref not in artifact_refs:artifact_refs.append(ref)
    def approval(step,m):
        nonlocal approval_status
        matches=[r for r in external_approvals if isinstance(r,dict) and r.get("step_id")==step["step_id"]]
        if not matches:
            approval_status="MISSING";raise Reject("REJECTED_APPROVAL","ERR_APPROVAL_MISSING")
        if len(matches)!=1:
            approval_status="INVALIDATED";raise Reject("REJECTED_APPROVAL","ERR_APPROVAL_INVALIDATED")
        r=matches[0]
        if r.get("issuer_channel")!="external_human_operator_fixture":
            approval_status="REJECTED_SELF_APPROVAL";raise Reject("REJECTED_APPROVAL","ERR_SELF_APPROVAL_PROHIBITED")
        if r.get("decision")=="DENY":
            approval_status="DENIED_BY_REVIEWER";raise Reject("REJECTED_APPROVAL","ERR_APPROVAL_DENIED")
        spec=SCHEMAS["agents.run-record.v0.1"].schema["properties"]["external_approval"]["properties"]["approval_records"]["items"]
        valid=Draft202012Validator(spec).is_valid(r)
        if not valid or r.get("decision")!="APPROVE" or r.get("plan_digest")!=plan_digest or r.get("tool_id")!=m["tool_id"] or r.get("tool_version")!=m["tool_version"] or r.get("action")!=m["action"] or r.get("approved_resource_bounds")!=plan["resource_bounds"] or r.get("evidence_digest")!=digest(r,("evidence_digest",)):
            approval_status="INVALIDATED";raise Reject("REJECTED_APPROVAL","ERR_APPROVAL_INVALIDATED")
        try:issued,expires=utc(r["issued_at_utc"]),utc(r["expires_at_utc"])
        except Reject:
            approval_status="INVALIDATED";raise Reject("REJECTED_APPROVAL","ERR_APPROVAL_INVALIDATED")
        if now()>=expires:
            approval_status="EXPIRED";raise Reject("REJECTED_APPROVAL","ERR_APPROVAL_EXPIRED")
        if issued>now() or expires<=issued or (expires-issued).total_seconds()>m["approval_policy"]["max_approval_ttl_seconds"]:
            approval_status="INVALIDATED";raise Reject("REJECTED_APPROVAL","ERR_APPROVAL_INVALIDATED")
        if r not in approved:approved.append(deepcopy(r))
        approval_status="APPROVED"
    try:
        ensure(isinstance(plan,dict),"REJECTED_SCHEMA","ERR_SCHEMA")
        enc=canonical(plan);ensure(len(enc)<=1_048_576,"REJECTED_SCHEMA","ERR_INPUT_LIMIT")
        plan_digest=digest(plan,("plan_digest",))
        order=plan_order(plan);deadline=utc(plan["deadline"]["not_after_utc"])
        ev("PLAN_VALIDATED")
        ensure(plan["graph_snapshot_ref"]=={"contract_id":"knowledge-graph.snapshot.v0.1","snapshot_id":snapshot["snapshot_id"],"snapshot_sha256":snapshot["snapshot_sha256"]},"FAILED_INTEGRITY","ERR_SNAPSHOT_DIGEST_MISMATCH")
        limits=plan["resource_bounds"];ensure(limits["max_retries_per_step"]==0 and len(enc)<=limits["max_total_input_bytes"],"REJECTED_POLICY","ERR_RESOURCE_LIMIT")
        ensure(type(step_cost_ms) is int and 0<=step_cost_ms<=300000,"REJECTED_SCHEMA","ERR_INVALID_HARNESS")
        req=any(s["approval_required"] or tools.get((s["tool_id"],s["tool_version"]),{}).get("approval_policy",{}).get("requires_external_approval",False) for s in order)
        for s in order:
            key=s["tool_id"],s["tool_version"]
            if key not in tools:
                code="ERR_PROHIBITED_CAPABILITY" if s["tool_id"].split(".")[0] in {"shell","network","credentials","filesystem","repo"} else "ERR_UNKNOWN_TOOL_OR_VERSION"
                raise Reject("REJECTED_POLICY",code)
            m=tools[key]
            ensure(Draft202012Validator(m["argument_contract"]).is_valid(s["typed_arguments"]),"REJECTED_POLICY","ERR_INVALID_TOOL_ARGUMENTS")
            ensure(s["approval_required"]==m["approval_policy"]["requires_external_approval"],"REJECTED_POLICY","ERR_APPROVAL_POLICY_MISMATCH")
            size=len(canonical(s["typed_arguments"]))
            ensure(size<=m["resource_ceilings"]["max_input_bytes"] and inputs+size<=limits["max_total_input_bytes"],"REJECTED_POLICY","ERR_RESOURCE_LIMIT")
            inputs+=size
        ev("POLICY_EVALUATED")
        for s in order:
            if s["approval_required"]:approval(s,tools[s["tool_id"],s["tool_version"]])
        if req:ev("APPROVAL_VERIFIED")
        for step in order:
            sid=step["step_id"];m=tools[step["tool_id"],step["tool_version"]]
            if cancel_after is not None and len(completed)>=cancel_after:raise Reject("CANCELLED","ERR_CANCELLED")
            if now()>=deadline or elapsed+step_cost_ms>plan["deadline"]["max_total_duration_ms"] or now()+timedelta(milliseconds=step_cost_ms)>=deadline:raise Reject("DEADLINE_EXCEEDED","ERR_DEADLINE")
            if step["approval_required"]:approval(step,m)
            ensure(step_cost_ms<=m["resource_ceilings"]["max_execution_ms"],"DEADLINE_EXCEEDED","ERR_TOOL_DEADLINE")
            ev("TOOL_STEP_STARTED",sid);executed+=1;elapsed+=step_cost_ms
            a=step["typed_arguments"];refs=[];arts=[]
            try:
                if fail_step==sid:raise Reject("FAILED_TOOL","ERR_TOOL_EXECUTION_FAILED")
                if step["tool_id"]=="kg.query_prerequisites":
                    entry=next((x for x in g["queries"] if x["arguments"]==a),None)
                    ensure(entry is not None,"FAILED_TOOL","ERR_FIXTURE_NOT_AVAILABLE")
                    result=deepcopy(entry["result"])
                    producer=result["status"];cid=result["contract_id"]
                    refs=[dict(repository="AZWORXSCIENCE/"+x["repository"],revision=x["revision"],path=x["path"],git_blob_sha=x["git_blob_sha"]) for x in result["provenance"]["source_refs"]]
                    arts=[artifact("knowledge-graph.snapshot.v0.1",snapshot["snapshot_id"],snapshot["snapshot_sha256"])]
                elif step["tool_id"]=="artifacts.read_result_record":
                    result=records.get(a["artifact_id"])
                    ensure(result is not None and result["lane"]==a["lane"] and digest(result)==a["expected_sha256"],"FAILED_INTEGRITY","ERR_ARTIFACT_INTEGRITY_FAILED")
                    ensure(result["schema_version"]==VERSION,"FAILED_INTEGRITY","ERR_UNSUPPORTED_CONTRACT_VERSION")
                    ensure(set(result)=={"artifact_id","lane","contract_id","schema_version","status","validation_level","license","note"} and all(isinstance(v,str) for v in result.values()),"FAILED_INTEGRITY","ERR_ARTIFACT_SCHEMA")
                    producer_contracts={"validation":("validation.result-record.v0.1",{"PASS","FAIL","SKIP","ERROR","NOT_RUN"}),"benchmarks":("benchmarks.result-record.v0.1",{"FAILED_CORRECTNESS_GATE"})}
                    ensure(result["lane"] in producer_contracts and result["contract_id"]==producer_contracts[result["lane"]][0] and result["status"] in producer_contracts[result["lane"]][1],"FAILED_INTEGRITY","ERR_ARTIFACT_SCHEMA")
                    ensure(result["validation_level"]=="L0" and result["license"]=="NOASSERTION","FAILED_INTEGRITY","ERR_GOVERNANCE")
                    producer=result["status"];cid=result["contract_id"];arts=[artifact(cid,result["artifact_id"],digest(result))]
                    result=dict(contract_id="agents.synthetic-artifact-envelope.v0.1",schema_version=VERSION,producer_record=result)
                else:
                    ensure(all(c in {n["concept_id"] for n in snapshot["nodes"]} for c in a["concept_ids"]),"FAILED_TOOL","ERR_UNKNOWN_CONCEPT")
                    result=dict(contract_id="agents.synthetic-dossier.v0.1",schema_version=VERSION,concept_ids=a["concept_ids"],dossier_id=a["dossier_id"],status="PROPOSED_ONLY")
                    producer=result["status"];cid=result["contract_id"]
                ensure(result["contract_id"]==m["result_contract"]["contract_id"] and result["schema_version"]==m["result_contract"]["schema_version"],"FAILED_INTEGRITY","ERR_RESULT_CONTRACT")
                output=len(canonical(result))
                ensure(output<=m["resource_ceilings"]["max_output_bytes"] and outputs+output<=limits["max_total_output_bytes"],"FAILED_TOOL","ERR_RESOURCE_LIMIT")
                outputs+=output
                # Read operation success is distinct from scientific producer status.
                ev("TOOL_STEP_COMPLETED",sid,sources=refs,artifacts=arts,producer_contract_id=cid,producer_status=producer,producer_validation_level="L0",producer_license="NOASSERTION")
                completed.append(sid)
            except Reject as e:
                ev("TOOL_STEP_FAILED",sid,outcome="ERROR",error=e.code);raise
    except Reject as e:
        status=e.status;err=e.code
        if status=="REJECTED_APPROVAL":ev("APPROVAL_REJECTED",outcome="ERROR",error=err)
        elif status=="CANCELLED":ev("WORKFLOW_CANCELLED",outcome="ERROR",error=err)
        elif status=="DEADLINE_EXCEEDED":ev("DEADLINE_EXCEEDED",outcome="ERROR",error=err)
        elif status=="FAILED_INTEGRITY":ev("INTEGRITY_VIOLATION",outcome="ERROR",error=err)
        started={e["step_id"] for e in events if e["event_type"]=="TOOL_STEP_STARTED"}
        for s in order:
            if s["step_id"] not in started:ev("TOOL_STEP_NOT_RUN",s["step_id"],outcome="NOT_RUN",error=err)
    ev("WORKFLOW_TERMINATED",outcome=status,error=err)
    if req and approval_status=="NOT_REQUIRED":approval_status="MISSING"
    record=dict(contract_id="agents.run-record.v0.1",schema_version=VERSION,run_id="run.synthetic."+(plan_digest or "invalid")[:16],
      plan_digest=plan_digest,tool_manifest_digest=bundle,status=status,external_approval=dict(required=req,status=approval_status,approval_records=approved),events=events,
      source_refs=source_refs,artifact_refs=artifact_refs,resource_usage=dict(steps_executed=executed,total_input_bytes=inputs,total_output_bytes=outputs,elapsed_ms=elapsed,peak_memory_mib=None),
      cancellation_outcome=dict(cancelled=status=="CANCELLED",reason=err if status=="CANCELLED" else None,completed_steps_before_cancel=completed if status=="CANCELLED" else []),
      deadline_outcome=dict(exceeded=status=="DEADLINE_EXCEEDED",deadline_utc=texttime(deadline) if deadline else None,observed_clock_utc=texttime(now())),
      diagnostics=dict(scientific_validation_level="L0",license="NOASSERTION",scientific_conclusion_claimed=False,warnings=["Synthetic clock and byte accounting only; memory not measured. No real tool execution or authorization."]))
    record["reproducible_content_digest"]=digest(record,("resource_usage","deadline_outcome"));record["record_digest"]=digest(record)
    schema("agents.run-record.v0.1",record,"FAILED_INTEGRITY","ERR_RUN_RECORD_SCHEMA")
    return record
