"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const {snapshotChanges}=require("../../web_control_plane/static/app.js");
test("snapshot comparison reports additions, changes and deletions, not improvement",()=>{
 assert.deepEqual(snapshotChanges([{path:"a.md",content_hash:"a"},{path:"b.md",content_hash:"b"}],
  [{path:"a.md",content_hash:"new"},{path:"c.md",content_hash:"c"}]),{added:1,changed:1,deleted:1});
});
test("first snapshot and unchanged reselection are not fake revisions",()=>{
 const notes=[{path:"a.md",content_hash:"hash"}];
 assert.deepEqual(snapshotChanges(null,notes),{added:1,changed:0,deleted:0});
 assert.deepEqual(snapshotChanges(notes,notes),{added:0,changed:0,deleted:0});
});
