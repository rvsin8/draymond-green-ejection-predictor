import React, { useEffect, useRef, useState } from 'react';
import { deriveView, formatTime, getAuthorizedSnapshot, MAX_INPUT, readSnapshotText } from './schedule.mjs';

function formatUTC(n:number){return new Date(n).toISOString().replace('T',' ').replace('.000Z',' UTC')}
const MODE = 'ejection';
const riskMode = MODE === 'ejection';
const label = (s:string)=>s.replace(/_/g,' ');

export default function App(){
  const [snapshot,setSnapshot]=useState<any>(null);
  const [clock,setClock]=useState(Date.now());
  const [url,setUrl]=useState('');
  const [authorized,setAuthorized]=useState(false);
  const [loading,setLoading]=useState(false);
  const [message,setMessage]=useState('');
  const pending=useRef<AbortController|null>(null);
  const request=useRef(0);
  useEffect(()=>{const timer=setInterval(()=>setClock(Date.now()),15000);return()=>{clearInterval(timer);pending.current?.abort();request.current++}},[]);
  const begin=()=>{pending.current?.abort();setSnapshot(null);setMessage('');setLoading(true);return ++request.current};
  const finish=(id:number,s:any,e?:unknown)=>{if(id!==request.current)return;setSnapshot(s);setMessage(e instanceof Error?e.message:e?'Unable to read source.':'');setClock(Date.now());setLoading(false)};
  async function fromFile(e:React.ChangeEvent<HTMLInputElement>){
    const file=e.target.files?.[0];e.target.value='';if(!file)return;const id=begin();
    try{if(file.size>MAX_INPUT)throw new Error('Snapshot exceeds 1 MB');finish(id,readSnapshotText(await file.text()));}
    catch(e){finish(id,null,e)}
  }
  async function fromUrl(e:React.FormEvent){
    e.preventDefault();if(!authorized)return;const id=begin();const controller=new AbortController();pending.current=controller;
    const timeout=setTimeout(()=>controller.abort(),12000);
    try{finish(id,await getAuthorizedSnapshot(url,{signal:controller.signal}));}
    catch(e){finish(id,null,controller.signal.aborted?new Error('Source request timed out. No schedule loaded.'):e);}
    finally{clearTimeout(timeout);if(pending.current===controller)pending.current=null}
  }
  function clear(){pending.current?.abort();request.current++;setSnapshot(null);setLoading(false);setMessage('');setClock(Date.now())}
  return <Dashboard {...{snapshot,clock,url,authorized,loading,message,fromFile,fromUrl,clear,setUrl,setAuthorized}} />;
}
export function Dashboard({snapshot=null,clock=Date.now(),url='',authorized=false,loading=false,message='',fromFile=()=>{},fromUrl=()=>{},clear=()=>{},setUrl=()=>{},setAuthorized=()=>{}}:any){
  const view=deriveView(snapshot,clock);
  const observed=view.state==='observed';
  return <main className="board">
    <header className="top"><div className="eyebrow">COURTSIDE / EVIDENCE FIRST</div><span className="badge">SOURCE-DRIVEN</span></header>
    <h1>{riskMode?'Draymond ejection monitor':'Will Draymond play today?'}</h1>
    <p className="intro">{riskMode?'Review the team schedule and its provenance. Ejection risk is withheld until a validated model exists.':'Read reported availability for a specific scheduled game. An injury report is not a prediction that a player will appear or finish the game.'}</p>
    <section className="hero" aria-labelledby="primary-title">
      <div><p className="eyebrow">{riskMode?'EJECTION RISK':'WILL PLAY?'}</p><h2 id="primary-title">{riskMode?'Not available':'Not confirmed'}</h2>
        <p>{riskMode?'No validated model, no probability. The team schedule alone cannot estimate ejection risk.':'A schedule or injury-report designation does not establish actual participation.'}</p>
      </div>
      <div className="next"><p className="eyebrow">NEXT RECORDED TEAM GAME</p>
        <h3>{loading?'Loading…':view.next?(view.next.away+' at '+view.next.home):'Unavailable'}</h3>
        {view.next?<p>{formatTime(view.next.startAt)} · {label(view.next.status)}</p>:<p>{observed?'No upcoming game is recorded in this source’s coverage.':'Import a fresh schedule snapshot to see sourced game details.'}</p>}
      </div>
    </section>
    <section className="panel" aria-labelledby="evidence-title">
      <div className="row"><h2 id="evidence-title">Evidence status</h2><span className={'state '+(observed?'ready':'pending')}>{loading?'Loading':view.state==='observed'?'Snapshot current by age':view.state==='stale'?'Stale snapshot':view.state==='out_of_coverage'?'Outside source coverage':'No source loaded'}</span></div>
      {snapshot&&<dl className="metadata"><div><dt>Provider supplied in snapshot</dt><dd>{snapshot.source.provider}</dd></div><div><dt>Source link</dt><dd><a href={snapshot.source.url} target="_blank" rel="noreferrer">{snapshot.source.url}</a></dd></div><div><dt>Retrieved at</dt><dd>{formatUTC(snapshot.source.retrievedAt)}</dd></div><div><dt>Coverage</dt><dd>{formatUTC(snapshot.coverage.startAt)} – {formatUTC(snapshot.coverage.endAt)}</dd></div></dl>}
      <p className="hint">A source label is a provenance record, not a certification. Schedule snapshots expire after six hours; availability reports after one hour. Check the original source before relying on it.</p>
      {!riskMode&&<div className="report"><h3>Reported availability</h3>
        {view.report?<><p className="value">{label(view.report.status)}</p><p>{formatUTC(view.report.reportedAt)} · <a href={view.report.sourceUrl} rel="noreferrer" target="_blank">Report source</a></p></>:<p>{view.reportState==='stale'?'Report is stale. No current designation shown.':'No matching fresh availability report has been supplied.'}</p>}
      </div>}
    </section>
    <section className="panel">
      <h2>Load a schedule snapshot</h2>
      <p>Import the normalized JSON format in the repository README, or load it from a public HTTPS feed you are authorized to use. Nothing is fetched automatically.</p>
      <label className="file">Select JSON file <input type="file" accept="application/json,.json" onChange={fromFile}/></label>
      <form onSubmit={fromUrl}><label htmlFor="source-url">Authorized JSON URL (no API keys)</label><div className="controls"><input id="source-url" type="url" placeholder="https://your-approved-source.example/schedule.json" value={url} onChange={e=>{setUrl(e.target.value);setAuthorized(false)}} required/><button type="submit" disabled={!authorized||loading}>Load</button><button type="button" className="secondary" onClick={clear}>Clear</button></div>
      <label className="permission"><input type="checkbox" checked={authorized} onChange={e=>setAuthorized(e.target.checked)}/> I am permitted to retrieve this feed; it contains no secret credentials.</label></form>
      <div role="status" aria-live="polite">{loading?'Loading source…':message?<p className="error">{message}</p>:''}</div>
    </section>
    <section className="panel">
      <h2>{observed?'Games recorded in source coverage':'Historical or unavailable schedule'}</h2>
      {!observed&&snapshot&&<p className="hint">Archived rows below are not a current prediction or live status.</p>}
      {view.games.length?<div className="scroll"><table><thead><tr><th>Scheduled time (device time zone)</th><th>Matchup</th><th>Source status at retrieval</th></tr></thead><tbody>{view.games.map(g=><tr key={g.id}><td>{formatTime(g.startAt)}</td><td>{g.away} at {g.home}</td><td>{label(g.status)}</td></tr>)}</tbody></table></div>:<p>No records loaded.</p>}
    </section>
    <footer>Unaffiliated educational project. <a href="https://www.nba.com/schedule/warriors" target="_blank" rel="noreferrer">NBA schedule</a> · <a href="https://www.nba.com/players/injury-report" target="_blank" rel="noreferrer">NBA injury report index</a> · <a href="https://developer.nba.com/get-started" target="_blank" rel="noreferrer">NBA developer portal</a></footer>
  </main>
}
