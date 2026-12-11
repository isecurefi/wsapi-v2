#!/usr/bin/env python3
"""Merge only promoted provider operations from a pinned backend into public V2."""
import argparse,hashlib,importlib.util,json,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def clean(v):
 if isinstance(v,dict):return {k:clean(x) for k,x in v.items() if not k.startswith('x-amazon-') and k not in ('example','x-code-samples','x-codeSamples')}
 if isinstance(v,list):return [clean(x) for x in v]
 return v

def sample(provider,path,method):
 pre=f'// client is authenticated with Bank: "{provider}".\n'
 if path.startswith('/certs/'):
  return pre+f'''// Admin mode; obtain credentials from protected user input.
declare const credentials: import("isecure-ts-client").{ 'MaventaCredentials' if provider=='maventa' else 'MobilePayCredentials'};
const {{ createProviderEnrollment }} = await import("isecure-ts-client");
const current = await client.getProviderConnection("{provider}");
const change = {{ expectedVersion: current.Version, idempotencyKey: crypto.randomUUID() }};
await client.enrollCert(createProviderEnrollment("{provider}", credentials, change, client.props.Company));'''
 if path.endswith('/check'):return pre+f'const readiness = await client.checkProviderConnection("{provider}");'
 if path.endswith('/connection'):
  if method=='get':return pre+f'// Admin mode. Returns metadata, never credentials.\nconst connection = await client.getProviderConnection("{provider}");'
  body=pre+f'// Admin mode. Retain the exact change and input if the result is uncertain.\nconst current = await client.getProviderConnection("{provider}");\nconst change = {{ expectedVersion: current.Version, idempotencyKey: crypto.randomUUID() }};\n'
  if method=='delete':return body+f'await client.disableProviderConnection("{provider}", change);'
  typ='MaventaCredentials' if provider=='maventa' else 'MobilePayCredentials'
  return body+f'declare const credentials: import("isecure-ts-client").{typ};\nawait client.updateProviderConnection("{provider}", credentials, change);'
 filetype='MAVENTA_INVOICE_JSON_V1' if provider=='maventa' else 'MOBILEPAY_FUNDS_JSON_V1'
 if '{FileReference}' in path:return pre+f'''// Data mode. Use the exact descriptor returned by listFiles.
declare const descriptor: {{ FileType: string; FileReference: string }};
const file = await client.downloadFile(descriptor.FileType, descriptor.FileReference);
// Decode file.Content as Base64 JSON; never log report contents.'''
 return pre+f'const files = await client.listFiles("{filetype}", "ALL");'

p=argparse.ArgumentParser();p.add_argument('--repository',required=True);p.add_argument('--revision',required=True);p.add_argument('--deployment',required=True);a=p.parse_args()
rev=subprocess.check_output(['git','rev-parse',a.revision+'^{commit}'],cwd=a.repository,text=True).strip()
inputs={n:subprocess.check_output(['git','show',rev+':ws-channel-api/'+n],cwd=a.repository) for n in ['config.json','__wsapi.json.tmpl','render.py']}
with tempfile.TemporaryDirectory() as tmp:
 folder=Path(tmp)
 for n,b in inputs.items():(folder/n).write_bytes(b)
 spec=importlib.util.spec_from_file_location('provider_render',folder/'render.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 source=json.loads(module.render_api(folder/'config.json',folder/'__wsapi.json.tmpl',{'__API_STAGE__':'v2','__AWS_ACCOUNT__':'507820410808','__API_ID__':'gky0hkiw7k','__USER_POOL_ID__':'eu-west-1_iTHy7kDHx','__API_HOST__':'ws-api.isecure.fi','__API_BASE_PATH__':'v2'}))
main=json.loads((ROOT/'wsapi_v2.json').read_text());paths={}
for provider in ['maventa','mobilepay']:
 selection={f'/certs/{provider}':['post'],f'/files/{provider}':['get'],f'/files/{provider}/{{FileType}}/{{FileReference}}':['get'],f'/providers/{provider}/check':['get'],f'/providers/{provider}/connection':['get','put','delete']}
 for path,methods in selection.items():
  paths[path]={}
  for method in methods:
   op=clean(source['paths'][path][method]);op['tags']=['Providers'];op['security']=[{'X-Api-Key':[],'Authorizer':[]}]
   name='Maventa' if provider=='maventa' else 'MobilePay'
   if path.startswith('/certs/'):op['summary']='Set up '+name+' connection (compatibility)'
   elif path.endswith('/connection') and method=='put':op['summary']='Set up or replace '+name+' connection'
   elif path.endswith('/connection') and method=='delete':op['summary']='Disable '+name+' connection'
   op['x-code-samples']=[{'lang':'TypeScript','label':'Official TypeScript SDK','source':sample(provider,path,method)}]
   paths[path][method]=op
# Existing bank schemas remain canonical; only add previously absent provider models.
pending=[paths];visited=set();definitions={}
while pending:
 v=pending.pop()
 if isinstance(v,dict):
  ref=v.get('$ref','')
  if ref.startswith('#/definitions/'):
   name=ref.split('/')[-1]
   if name not in visited:
    visited.add(name);schema=clean(source['definitions'][name]);definitions[name]=schema;pending.append(schema)
  pending.extend(v.values())
 elif isinstance(v,list):pending.extend(v)
for path,methods in paths.items():main['paths'][path]=methods
for name,schema in definitions.items():
 if name not in main['definitions']:main['definitions'][name]=schema
main['info']['version']='v2.21.0'
guide=(ROOT/'provider-guide.md').read_text()
marker='\n\n## Maventa and MobilePay\n'
main['info']['description']=main['info']['description'].split(marker)[0]+'\n\n'+guide
main.setdefault('tags',[])
main['tags']=[x for x in main['tags'] if x['name']!='Providers']+[{'name':'Providers','description':'Maventa and MobilePay: own authorized credentials, explicitly enabled access and read-only files.'}]
data=json.dumps(main,ensure_ascii=False,indent=2)+'\n';(ROOT/'wsapi_v2.json').write_text(data)
metadata={'repository':'https://github.com/isecurefi/aws','revision':rev,'sourceFiles':{n:hashlib.sha256(v).hexdigest() for n,v in inputs.items()},'guideSha256':hashlib.sha256(guide.encode()).hexdigest(),'productionV2Deployment':a.deployment,'verifiedAt':'2026-12-11','providerVersions':{'maventa':'5','mobilepay':'5'},'operations':14}
(ROOT/'provider-v2.source.json').write_text(json.dumps(metadata,indent=2)+'\n')
print('Added 14 supported provider operations; preserved existing bank operations')
