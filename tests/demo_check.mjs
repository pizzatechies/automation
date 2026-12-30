// Runs the browser demo's code outside a browser for tests/test_demo.py. Questions come in as JSON, answers go out.
import { pathToFileURL } from "node:url";

const load = (name) => import(pathToFileURL(`${process.argv[2]}/${name}.js`).href);
const { Boma, check, describe, describeRule, handle, problems } = await load("house");
const { respond } = await load("chat");
let given = "";
for await (const chunk of process.stdin) given += chunk;
const { devices = [], actions = [], rules = [], calls = [], chats = [] } = JSON.parse(given);
const byId = new Map(devices.map((d) => [d.id, d]));

const snapshot = (boma) => Object.fromEntries([...boma.house.devices.values()].map((d) => [d.id, d.state]));

console.log(JSON.stringify({
  actions: actions.map(([action, unattended]) => {
    const device = byId.get(action.device_id), verdict = check(device, action, unattended);
    return [verdict.level, verdict.reason, verdict.level === "refuse" ? "" : describe(device, action)];
  }),
  rules: rules.map((rule) => {
    const wrong = problems(rule, byId);
    return [wrong, wrong.length ? [] : describeRule(rule, byId)];
  }),
  calls: ((boma) => calls.map(([method, path, body]) => {
    const waiting = boma.approvals()[0]?.id;
    return handle(boma, method, path.replace("{ask}", waiting), body);
  }))(new Boma()),
  chats: chats.map((messages) => {
    const boma = new Boma();
    return messages.map((words) => {
      if (words === "[approve]") return { reply: boma.answer(boma.approvals()[0].id, true).result, state: snapshot(boma) };
      if (words.startsWith("[")) {
        boma.house.pretend(...words.slice(1, -1).split("="));
        return { state: snapshot(boma) };
      }
      const before = snapshot(boma), reply = respond(boma, words), after = snapshot(boma);
      return { reply, changed: Object.fromEntries(Object.entries(after).filter(([k, v]) => before[k] !== v)),
        asks: boma.approvals().map((a) => [a.title, ...a.lines]), state: after };
    });
  }),
}));
