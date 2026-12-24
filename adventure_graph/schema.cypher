// adventure-graph store schema, version 1 (ofm-adventure/1).
//
// (:Adventure {id, version, title_<lang>, meta})                the adventure's own record (meta: its JSON)
// (:Node:<Kind> {id, kind, visibility, name_<lang>, ...})       every node of the adventure
// (a:Node)-[:LEADS_TO|REVEALS|POINTS_TO|... {visibility}]->(b:Node)
// (:Issue {id, kind, severity, detail})-[:INVOLVES]->(:Node)    check results, kept in the file
// (:Edit {id, op, args, note, author, ts, status})-[:TOUCHED]->(:Node)   every proposed edit that was accepted

CREATE CONSTRAINT adventure_id IF NOT EXISTS FOR (a:Adventure) REQUIRE a.id IS UNIQUE;
CREATE CONSTRAINT node_id IF NOT EXISTS FOR (n:Node) REQUIRE n.id IS UNIQUE;
CREATE CONSTRAINT issue_id IF NOT EXISTS FOR (i:Issue) REQUIRE i.id IS UNIQUE;
CREATE CONSTRAINT edit_id IF NOT EXISTS FOR (e:Edit) REQUIRE e.id IS UNIQUE;
CREATE INDEX node_kind IF NOT EXISTS FOR (n:Node) ON (n.kind);
CREATE INDEX node_visibility IF NOT EXISTS FOR (n:Node) ON (n.visibility);
CREATE INDEX issue_kind IF NOT EXISTS FOR (i:Issue) ON (i.kind)
