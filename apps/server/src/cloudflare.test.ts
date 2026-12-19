import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { expect, it } from 'vitest';
import { CloudflareIntegration,cloudflareOrigin,checkRemoteOrigin,tunnelMissing } from './cloudflare.js';

const OLD='11111111-1111-4111-8111-111111111111',NEW='22222222-2222-4222-8222-222222222222';
function deletedTunnel(listed:{id:string}[]=[],refuse='') {
  const data=fs.mkdtempSync(path.join(os.tmpdir(),'kmc-cloudflare-')),dir=path.join(data,'cloudflare');fs.mkdirSync(dir);
  fs.writeFileSync(path.join(dir,'config.json'),JSON.stringify({origin:'https://timers.example.com',tunnelId:OLD,enabled:true}));
  fs.writeFileSync(path.join(dir,'credentials.json'),JSON.stringify({TunnelID:OLD}));
  const service=new CloudflareIntegration(data,data) as any,calls:string[][]=[],control={refuse};
  service.certificate=path.join(dir,'credentials.json');service.missing=true;service.start=()=>{};
  service.command=async(args:string[])=> {
    calls.push(args);if(args[0]===control.refuse)throw new Error('refused');
    if(args[0]==='create')fs.writeFileSync(args[args.indexOf('--credentials-file')+1]!,JSON.stringify({TunnelID:NEW}));
    return args[0]==='list'?JSON.stringify(listed):'';
  };
  const read=(name:string)=>JSON.parse(fs.readFileSync(path.join(dir,name),'utf8'));
  return {service,calls,control,read};
}

it('fixed Cloudflare hosts are HTTPS origins without credentials, ports or paths',()=> {
  expect(cloudflareOrigin('cronometro.example.com')).toBe('https://cronometro.example.com');
  for(const url of ['http://example.com','https://user:password@example.com','https://example.com:4433','https://example.com/admin','https://127.0.0.1','https://localhost','https://example.com/?token=secret'])
    expect(()=>cloudflareOrigin(url)).toThrow();
});
it('edge connectivity alone cannot mark a public link ready',async()=> {
  const probe=(response:Response)=>checkRemoteOrigin('https://timers.example.com','expected',async()=>response);
  expect(await probe(new Response('Bad gateway',{status:502}))).toBe(false);
  expect(await probe(new Response('Other website',{status:200}))).toBe(false);
  expect(await probe(new Response('Old cached app',{status:200,headers:{'x-kmc-instance':'previous'}}))).toBe(false);
  expect(await probe(new Response('Remote app',{status:200,headers:{'x-kmc-instance':'expected'}}))).toBe(true);
});
it('recognizes only the deleted tunnel answer',()=> {
  expect(tunnelMissing('ERR Register tunnel error from server side error="Unauthorized: Tunnel not found" connIndex=0')).toBe(true);
  expect(tunnelMissing('ERR Failed to dial a quic connection error="timeout: no recent network activity"')).toBe(false);
});
it('a deleted tunnel is recreated and takes back only its own address',async()=> {
  const same=deletedTunnel();await same.service.setup('https://timers.example.com');
  expect(same.calls.map(args=>args[0])).toEqual(['list','create','route']);
  expect(same.calls[2]).toEqual(['route','dns','--overwrite-dns',NEW,'timers.example.com']);
  expect(same.read('config.json').tunnelId).toBe(NEW);
  expect(same.read('credentials.json').TunnelID).toBe(NEW);
  expect(same.read(`credentials.${OLD}.json`).TunnelID).toBe(OLD);
  const other=deletedTunnel();await other.service.setup('https://other.example.com');
  expect(other.calls[2]).toEqual(['route','dns',NEW,'other.example.com']);
});
it('a tunnel still listed in the account is never replaced',async()=> {
  const {service,calls,read}=deletedTunnel([{id:OLD}]);await service.setup('https://timers.example.com');
  expect(calls.map(args=>args[0])).toEqual(['list']);
  expect(read('config.json').tunnelId).toBe(OLD);
});
it('a refused address keeps the old configuration and the retry reuses the new tunnel',async()=> {
  const {service,calls,control,read}=deletedTunnel([],'route');
  await expect(service.setup('https://timers.example.com')).rejects.toThrow('refused');
  expect(read('config.json').tunnelId).toBe(OLD);
  control.refuse='';await service.setup('https://timers.example.com');
  expect(calls.map(args=>args[0])).toEqual(['list','create','route','list','route']);
  expect(read('config.json').tunnelId).toBe(NEW);
});
