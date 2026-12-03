import { expect,test } from "@playwright/test";
import { missingLocalArtifacts, modelArtifact } from "./local-artifacts.mjs";

async function login(page) {
  const response=await page.request.post('/api/v1/auth/login',{data:{username:process.env.MEDTWIN_E2E_USERNAME,password:process.env.MEDTWIN_E2E_PASSWORD}});
  expect(response.ok()).toBeTruthy();const token=(await response.json()).access_token;
  await page.addInitScript(token=>localStorage.setItem('medtwin_token',token),token);
  return {Authorization:`Bearer ${token}`};
}

test('PBC survival respects checkpoint availability and uses reviewed inputs for local inference',async({page})=>{
  const headers=await login(page);
  const modelId = "pbc_mayo_survival_cox";
  const missing = missingLocalArtifacts([modelArtifact(modelId, "checkpoint_path")]);
  const contractResponse = await page.request.get(`/api/v1/research-models/${modelId}/survival-contract`, {headers});
  if (missing.length) {
    expect(contractResponse.status()).toBe(400);
    expect((await contractResponse.json()).detail).toContain("CHECKPOINT_MISSING");
    return;
  }
  expect(contractResponse.ok()).toBe(true);
  const contract = await contractResponse.json();
  expect(contract.runnable).toBe(true);
  await page.goto('/risk');await page.getByRole('button',{name:'Open survival research inputs',exact:true}).first().click();
  for(const field of contract.fields) {
    const input=page.getByLabel(`Survival ${field.name}`,{exact:true});
    if(field.allowed_values)await input.selectOption(String(field.allowed_values[0]));
    else await input.fill(String((field.minimum+field.maximum)/2));
  }
  await page.getByLabel('I reviewed the source population and units for this research input.').check();
  const response=page.waitForResponse(r=>r.url().endsWith('/pbc_mayo_survival_cox/survival-inference')&&r.request().method()==='POST');
  await page.getByRole('button',{name:'Compute frozen research survival estimates',exact:true}).click();
  const result=await(await response).json();expect(result.stored).toBe(false);expect(result.clinical_activation).toBe(false);
  await expect(page.getByRole('region',{name:'Research survival estimates'})).toContainText('1826 days');
  const numericField=contract.fields.find(field=>!field.allowed_values);
  await page.getByLabel(`Survival ${numericField.name}`,{exact:true}).fill(String(numericField.minimum));
  await expect(page.getByRole('region',{name:'Research survival estimates'})).toHaveCount(0);
  await page.getByRole('button',{name:'Open survival research inputs',exact:true}).last().click();
  await expect(page.getByRole('status').filter({hasText:'did not outperform'})).toBeVisible();
  await page.screenshot({path:test.info().outputPath('research-survival.png'),fullPage:true});
});

test('catalogue distinguishes real routes, failed quality gates and legacy providers',async({page})=>{
  const headers=await login(page);
  for(const [identity,state] of [['medcat_adapter','MEDCAT_MODEL_PACK_UNAVAILABLE'],['ecg_mitbih_beat_classifier','EVALUATION_ONLY'],['heart_failure_survival_cox','EVALUATION_ONLY'],['brain_imaging_adapter','LEGACY_PLACEHOLDER']]) {
    const missing = state === "EVALUATION_ONLY" ? missingLocalArtifacts([modelArtifact(identity, "checkpoint_path")]) : [];
    const response=await page.request.get(`/api/v1/models/${identity}`,{headers});expect(response.ok()).toBeTruthy();
    const record=await response.json();expect(record.execution.state).toBe(missing.length ? "BLOCKED" : state);expect(record.execution.can_run_new_inputs).toBe(false);
    if (missing.length) expect(record.research_gate.blockers).toContain("CHECKPOINT_MISSING");
  }
  const heartFailureMissing = missingLocalArtifacts([modelArtifact("heart_failure_survival_cox", "checkpoint_path")]);
  const rejected=await page.request.post('/api/v1/research-models/heart_failure_survival_cox/survival-inference',{headers,data:{values:{},population_confirmed:true}});
  expect(rejected.status()).toBe(400);expect((await rejected.json()).detail).toContain(heartFailureMissing.length ? "CHECKPOINT_MISSING" : "BRIER_SKILL");
  await page.goto('/models?search=brain_imaging_adapter');
  await expect(page.getByRole('textbox',{name:'Search models',exact:true})).toHaveValue('brain_imaging_adapter');
});
