import assert from 'node:assert/strict';
import {describeJevCapabilityFabric,providersByFunction,resolveJevExternalProvider} from './jev-capability-fabric.mjs';
assert.equal(describeJevCapabilityFabric().providerCount,25);
assert.equal(resolveJevExternalProvider('pydantic-ai').revision,'6bc07cf18b0641ea92343d8c589cfb922108b802');
assert.equal(resolveJevExternalProvider('vllm').canonicalOwner,'N07');
assert.ok(providersByFunction('typed-decision.schema').some(p=>p.id==='pydantic-ai'));
assert.ok(providersByFunction('decision.context.memory').some(p=>p.id==='mem0'));
assert.throws(()=>resolveJevExternalProvider('unknown'),/JEV_EXTERNAL_PROVIDER_UNKNOWN/);
console.log('JEV 25-source capability fabric: PASS');
const returned=resolveJevExternalProvider('pydantic-ai');
returned.meshTargets.push('UNAUTHORIZED');
assert.ok(!resolveJevExternalProvider('pydantic-ai').meshTargets.includes('UNAUTHORIZED'));
const fabric=describeJevCapabilityFabric();
fabric.providers.splice(0,1);
assert.equal(describeJevCapabilityFabric().providerCount,25);
const {describeJevResidentRuntime}=await import('./jev-resident-runtime.mjs');
const runtime=describeJevResidentRuntime();
assert.equal(runtime.executionBoundary,'N07:jev.systemone@1.0.0');
assert.deepEqual(runtime.executableCapabilities,[]);
assert.equal(runtime.runtimeState,'CATALOG_ONLY_PROVIDER_RUNTIME_NOT_EXECUTED');
const fs=await import('node:fs/promises');
const manifest=JSON.parse(await fs.readFile(new URL('../integrations/soul-25-augmentation.json',import.meta.url),'utf8'));
const prior=JSON.parse(await fs.readFile(new URL('../integrations/genealogy/jev-fabric-16-source-0143980.json',import.meta.url),'utf8'));
const boundary=JSON.parse(await fs.readFile(new URL('../integrations/capability-boundary.json',import.meta.url),'utf8'));
assert.equal(manifest.external_provider_count,25);
assert.equal(boundary.upstream_capability_source_count,25);
assert.deepEqual(manifest.external_providers.map(p=>p.id),describeJevCapabilityFabric().providers.map(p=>p.id));
for(const old of prior.external_providers){
 const current=manifest.external_providers.find(p=>p.id===old.id);
 assert.deepEqual(current.genealogy.prior_record,old);
}
for(const entry of manifest.external_providers){
 const original=resolveJevExternalProvider(entry.id);
 assert.equal(entry.revision,original.revision);
 assert.equal(entry.source,original.source);
 assert.equal(entry.canonicalOwner,original.canonicalOwner);
 assert.deepEqual(entry.meshTargets,original.meshTargets);
 assert.equal(entry.runtime_state,'NOT_EXECUTED_IN_JEV_FABRIC');
}
assert.deepEqual(manifest.integration_runtime.provider_executable_capabilities,[]);
console.log('JEV 16/25 source genealogy and ownership reconciled: PASS');
