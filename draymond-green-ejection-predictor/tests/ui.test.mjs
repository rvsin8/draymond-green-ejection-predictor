import test from "node:test";
import assert from "node:assert/strict";
import React from "react";
import {renderToStaticMarkup} from "react-dom/server";
import {createServer} from "vite";
import {validateSnapshot,SCHEDULE_STALE_MS,REPORT_STALE_MS} from "../src/app/schedule.mjs";
const now=Date.parse("2030-01-02T00:00:00Z");
const sample={schema:1,kind:"test-only",subject:"Draymond Green",team:"TST",source:{provider:"TEST ONLY",url:"https://fixture.example/schedule",retrievedAt:new Date(now).toISOString()},coverage:{startAt:"2030-01-01T00:00:00Z",endAt:"2030-01-10T00:00:00Z"},games:[{id:"fixture",startAt:"2030-01-03T00:00:00Z",home:"TST",away:"TST2",status:"scheduled"}],reports:[{gameId:"fixture",status:"questionable",sourceUrl:"https://fixture.example/report",reportedAt:new Date(now).toISOString()}]};
const snapshot=validateSnapshot(sample,{allowFixture:true,now});
test("real React entry component's initial and status-specific markup",async()=>{
  const server=await createServer({server:{middlewareMode:true},appType:"custom",optimizeDeps:{noDiscovery:true,include:[]},cacheDir:".vite-test"});
  try{
    const {default:App,Dashboard}=await server.ssrLoadModule("/src/app/App.tsx");
    let html=renderToStaticMarkup(React.createElement(App));
    assert.match(html,/No source loaded/);assert.match(html,/Unavailable/);
    assert.doesNotMatch(html,/\d+%/); assert.doesNotMatch(html,/TST2/);
    const render=(props)=>renderToStaticMarkup(React.createElement(Dashboard,{clock:now,...props}));
    html=render({loading:true});assert.match(html,/Loading source/);assert.doesNotMatch(html,/TST2/);
    html=render({message:"Invalid snapshot"});assert.match(html,/Invalid snapshot/);assert.match(html,/No source loaded/);
    html=render({snapshot});assert.match(html,/TST2 at TST/);assert.match(html,/Snapshot current by age/);assert.match(html,/TEST ONLY/);assert.doesNotMatch(html,/\d+%/);
    const stale=render({snapshot,clock:now+SCHEDULE_STALE_MS+1});assert.match(stale,/Stale snapshot/);assert.match(stale,/Historical or unavailable schedule/);assert.match(stale,/Unavailable/);
    if(html.includes("Reported availability")){assert.match(html,/questionable/);assert.match(render({snapshot,clock:now+REPORT_STALE_MS+1}),/Report is stale/)}
    else{assert.match(html,/No validated model/);assert.doesNotMatch(html,/questionable/)}
  } finally {await server.close()}
});
