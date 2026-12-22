// Normalized schedule snapshots. No default games, status or predictions.
export const SCHEMA = 1;
export const SUBJECT = "Draymond Green";
export const MAX_INPUT = 1024 * 1024;
export const SCHEDULE_STALE_MS = 6 * 60 * 60 * 1000;
export const REPORT_STALE_MS = 60 * 60 * 1000;
const validGameStates = new Set(["scheduled","in_progress","final","postponed","cancelled","unknown"]);
const validReports = new Set(["available","out","doubtful","questionable","probable","not_yet_submitted","not_listed","unknown"]);
const text = (v,label,max=120) => {
  if (typeof v !== "string" || !v.trim() || v.length > max || /[\u0000-\u001f\u007f]/.test(v)) throw new Error("Invalid " + label);
  return v.trim();
};
const time = (v,label) => {
  if (typeof v !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d{1,3})?)?Z$/.test(v)) throw new Error("Invalid UTC " + label);
  const ms = Date.parse(v);
  if (!Number.isFinite(ms)) throw new Error("Invalid UTC " + label);
  // Date.parse silently normalizes impossible dates such as Feb 30.
  const d = new Date(ms).toISOString();
  if (d.slice(0,16) !== v.slice(0,16) || (v.length >= 20 && d.slice(17,19) !== v.slice(17,19))) throw new Error("Invalid UTC " + label);
  return ms;
};
const keys = (o, allowed, label) => {
  if (!o || typeof o !== "object" || Array.isArray(o) || Object.keys(o).some(k => !allowed.includes(k))) throw new Error("Unexpected fields in " + label);
};
export function validateUrl(raw) {
  const url = new URL(text(raw,"source URL",1000));
  if (url.protocol!=="https:" || url.username || url.password || url.hash || url.search) throw new Error("Use a public HTTPS URL without credentials, query or fragments");
  return url.href;
}
export function validateSnapshot(input,{allowFixture=false,now=Date.now()}={}) {
  keys(input,["schema","kind","subject","team","source","coverage","games","reports"],"snapshot");
  if (input.schema!==SCHEMA) throw new Error("Unsupported snapshot schema");
  if (input.kind !== "observed" && !(allowFixture && input.kind === "test-only")) throw new Error("Test-only or unknown data refused by the dashboard");
  if (input.subject !== SUBJECT) throw new Error("Wrong player in source snapshot");
  const team = text(input.team,"team",30);
  keys(input.source,["provider","url","retrievedAt"],"source");
  const source={provider:text(input.source.provider,"provider"),url:validateUrl(input.source.url),retrievedAt:time(input.source.retrievedAt,"source time")};
  if(source.retrievedAt>now+300000) throw new Error("Snapshot retrieval time is in the future");
  keys(input.coverage,["startAt","endAt"],"coverage");
  const coverage={startAt:time(input.coverage.startAt,"coverage start"),endAt:time(input.coverage.endAt,"coverage end")};
  if(coverage.endAt<=coverage.startAt || coverage.endAt-coverage.startAt>370*86400000) throw new Error("Invalid coverage interval");
  if(!Array.isArray(input.games)||input.games.length>500) throw new Error("Invalid games list");
  const ids=new Set();
  const games=input.games.map(g=>{
    keys(g,["id","startAt","home","away","status"],"game");
    const id=text(g.id,"game ID",100), startAt=time(g.startAt,"game time"),home=text(g.home,"home team",30),away=text(g.away,"away team",30);
    if(ids.has(id)||home===away||![home,away].includes(team)||startAt<coverage.startAt||startAt>=coverage.endAt||!validGameStates.has(g.status)) throw new Error("Invalid or duplicate game");
    ids.add(id);
    return {id,startAt,home,away,status:g.status};
  }).sort((a,b)=>a.startAt-b.startAt);
  if(input.reports!==undefined && (!Array.isArray(input.reports)||input.reports.length>500)) throw new Error("Invalid reports list");
  const reportIds=new Set();
  const reports=(input.reports??[]).map(r=>{
    keys(r,["gameId","status","sourceUrl","reportedAt"],"availability report");
    const gameId=text(r.gameId,"report game ID",100),reportedAt=time(r.reportedAt,"report time"),sourceUrl=validateUrl(r.sourceUrl);
    if(!ids.has(gameId)||reportIds.has(gameId)||!validReports.has(r.status)||reportedAt>now+300000||reportedAt>source.retrievedAt+300000) throw new Error("Invalid or duplicate availability report");
    reportIds.add(gameId);
    return {gameId,status:r.status,sourceUrl,reportedAt};
  });
  return {kind:input.kind,subject:SUBJECT,team,source,coverage,games,reports};
}
export function deriveView(snapshot,now=Date.now()) {
  if(!snapshot) return {state:"missing",next:null,games:[],report:null,reportState:"missing"};
  const stale=now-snapshot.source.retrievedAt>SCHEDULE_STALE_MS;
  const coversNow=now>=snapshot.coverage.startAt&&now<snapshot.coverage.endAt;
  const next=snapshot.games.find(g=>(g.status==="scheduled"&&g.startAt>=now)||(g.status==="in_progress"&&g.startAt<=now))??null;
  if(stale||!coversNow) return {state:stale?"stale":"out_of_coverage",next:null,games:snapshot.games,report:null,reportState:"missing"};
  let report=next?snapshot.reports.find(r=>r.gameId===next.id)??null:null;
  const reportState=!report?"missing":now-report.reportedAt>REPORT_STALE_MS?"stale":"observed";
  if(reportState!=="observed") report=null;
  return {state:"observed",next,games:snapshot.games,report,reportState};
}
export async function getAuthorizedSnapshot(url,{fetcher=fetch,signal,now=Date.now()}={}) {
  const clean=validateUrl(url);
  const response=await fetcher(clean,{method:"GET",credentials:"omit",redirect:"error",cache:"no-store",referrerPolicy:"no-referrer",signal,headers:{Accept:"application/json"}});
  if(!response.ok) throw new Error("Source request failed ("+response.status+")");
  const type=response.headers.get("content-type")??"";
  if(!type.toLowerCase().includes("application/json")) throw new Error("Source did not provide JSON");
  const length=Number(response.headers.get("content-length")??0);
  if(length>MAX_INPUT) throw new Error("Source exceeds 1 MB");
  // Enforce a hard streaming size bound, including responses without Content-Length.
  const reader=response.body?.getReader();
  if(!reader) throw new Error("Response has no readable body");
  const decoder=new TextDecoder("utf-8",{fatal:true});
  let total=0,body="";
  try {
    while(true){const {done,value}=await reader.read();if(done) break;total+=value.byteLength;if(total>MAX_INPUT){await reader.cancel();throw new Error("Source exceeds 1 MB")}body+=decoder.decode(value,{stream:true});}
    body+=decoder.decode();
  } finally {reader.releaseLock();}
  return validateSnapshot(JSON.parse(body),{now});
}
export function readSnapshotText(body,now=Date.now()) {
  if(typeof body!=="string" || new TextEncoder().encode(body).byteLength>MAX_INPUT) throw new Error("Snapshot exceeds 1 MB");
  return validateSnapshot(JSON.parse(body),{now});
}
export const formatTime=(ms)=>new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short",timeZoneName:undefined}).format(new Date(ms));
