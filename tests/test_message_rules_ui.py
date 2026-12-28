"""Regras do formulário de Mensagens com o motor real dos processos."""
from pathlib import Path
import subprocess


################################################################################
# (1) VISIBILIDADE, VALORES GUARDADOS E ACESSO POR OBJETO
################################################################################

def test_message_grid_enforces_subsequent_rules():
    template = Path("templates/new_user.html").read_text(encoding="utf-8")
    assert 'data-rule-source="{{ field.source_key }}"' in template
    assert 'data-process-rules-menu="sessoes"' in template
    state = Path("static/js/new_user/01_state.js").read_text(encoding="utf-8")
    grid = Path("static/js/new_user/06_dynamic_process_card.js").read_text(encoding="utf-8")
    script = """
const assert = require("node:assert/strict");
const normalizeMenuKey = s => (s || "").trim().toLowerCase();
const normalizeLookupText = normalizeMenuKey;
const processSubsequentOperators = new Set(["equals","not_equals","is_empty","is_not_empty"]);
const relayoutProcessGridV1 = () => {};
""" + state[state.index("function normalizeProcessSubsequentOperator"):state.index("function getFieldSectionMap")] + grid[
        grid.index("function applyLinkedRestrictionsV1"):grid.index("function setupProcessLayoutGridsV2")
    ] + """
const rules = [
  {trigger_field:"active", trigger_value:"true", field_key:"text", effect:"readonly"},
  {trigger_field:"active", trigger_value:"true", field_key:"token"},
  {trigger_field:"text", trigger_value:"edited", field_key:"extra"},
  {trigger_field:"token", operator:"is_not_empty", field_key:"secret_trigger"},
  {trigger_field:"active", trigger_value:"true", field_key:"protected"}
];
const getSidebarMenuSetting = () => ({process_subsequent_fields:rules});
const inputs = {active:{type:"checkbox", checked:true}, text:{value:"initial"},
  token:{type:"password",value:""}, clear:{type:"checkbox",checked:false},
  extra:{value:""}, protected:{value:"",disabled:true}, secret_trigger:{value:""}};
const rows = Object.keys(inputs).filter(k=>k!=="clear").map(k=>({
  dataset:{ruleSource:k},style:{},querySelectorAll:()=>k==="token"?[inputs.token,inputs.clear]:[inputs[k]]
}));
const linked = [{key:"custom",el:{dataset:{ruleLinked:"text"}}}];
const hidden = new Set(["text"]);
const locked = new Set(["text"]);
applyLinkedRestrictionsV1(linked,hidden,locked);
assert.ok(hidden.has("custom") && locked.has("custom"));
const events = {};
const submit = {dataset:{}};
bindProcessGridRulesV2({dataset:{processRulesMenu:"menu",processRulesSection:"section"},
  querySelectorAll:s=>s==="[data-rule-source]"?rows:[],closest:()=>({querySelector:()=>submit}),
  addEventListener:(name,fn)=>{events[name]=fn;}});
assert.equal(inputs.text.disabled,true);
inputs.token.value="fixture";
events.input();
assert.equal(inputs.secret_trigger.disabled,true);
inputs.active.checked=false;
events.change();
assert.equal(inputs.text.disabled,false);
assert.equal(inputs.clear.disabled,true);
assert.equal(rows[2].style.display,"none");
inputs.text.value="edited";
events.input();
assert.equal(inputs.extra.disabled,false);
inputs.active.checked=true;
events.change();
assert.equal(inputs.text.value,"initial");
assert.equal(inputs.extra.disabled,true);
assert.equal(inputs.protected.disabled,true);
assert.equal(inputs.clear.disabled,false);
rules.push({trigger_field:"active",trigger_value:"true",field_key:"section",effect:"hide"});
events.input();
assert.equal(submit.disabled,true);
inputs.active.checked=false;
events.input();
assert.equal(submit.disabled,false);
"""
    subprocess.run(["node", "-e", script], check=True, timeout=15)
