#!/usr/bin/env python3
"""Loopback menu workshop with version-checked, atomic, project-local saves."""
import argparse,hashlib,json,os,re,socket,tempfile,threading,time
from ipaddress import IPv4Address
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
from pathlib import Path
from project_paths import ROOT,ARTIFACTS
from menu_workshop_assets import validate,compile_project,export_zip
DELIVERY=ARTIFACTS/'delivery/main-menu';WORK=ROOT/'work/menu-workshop';LOCK=threading.Lock()
def revision(path):return hashlib.sha256(path.read_bytes()).hexdigest()if path.exists()else None
def save_project(project,path,base_revision):
 validate(project)
 with LOCK:
  current=revision(path)
  if current!=base_revision:return False,current
  path.parent.mkdir(parents=True,exist_ok=True)
  if path.exists():
   history=path.parent/'history';history.mkdir(exist_ok=True);(history/(path.stem+'-'+str(time.time_ns())+'.json')).write_bytes(path.read_bytes())
  fd,name=tempfile.mkstemp(prefix='.project-',suffix='.json',dir=path.parent)
  try:
   with os.fdopen(fd,'w')as f:json.dump(project,f,separators=(',',':'));f.write('\n');f.flush();os.fsync(f.fileno())
   os.replace(name,path)
  finally:
   if os.path.exists(name):os.unlink(name)
  return True,revision(path)
class Handler(SimpleHTTPRequestHandler):
 work_root=WORK
 def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(DELIVERY),**kwargs)
 def end_headers(self):self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');super().end_headers()
 def reply(self,code,value):
  raw=json.dumps(value).encode();self.send_response(code);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(raw)));self.end_headers();
  try:self.wfile.write(raw)
  except (BrokenPipeError,ConnectionResetError):pass
 def project_path(self):
  query=parse_qs(urlsplit(self.path).query);menu=query.get('menu',['main-menu'])[0];variant=query.get('variant',['sh-operators'])[0]
  assert re.fullmatch('[a-z0-9_-]{1,64}',menu)and re.fullmatch('[a-z0-9_-]{1,64}',variant)
  return self.work_root/menu/(variant+'.json')
 def do_GET(self):
  if urlsplit(self.path).path=='/api/project':
   try:
    path=self.project_path();return self.reply(200,dict(project=json.loads(path.read_text())if path.exists()else None,revision=revision(path),storage=str(path)))
   except (ValueError,AssertionError):return self.reply(400,dict(error='Invalid project identity'))
  if not Path(self.translate_path(self.path)).resolve().is_relative_to(DELIVERY.resolve()):return self.send_error(403)
  super().do_GET()
 def do_POST(self):
  endpoint=urlsplit(self.path).path
  if endpoint not in ['/api/project','/api/analyze','/api/export','/api/restore-plate']:return self.send_error(404)
  if self.headers.get('Origin','http://'+self.headers.get('Host',''))!='http://'+self.headers.get('Host',''):return self.send_error(403)
  try:
   size=int(self.headers.get('Content-Length',0));assert 0<size<=2000000
   assert self.headers.get('Content-Type','').split(';')[0]=='application/json'
   body=json.loads(self.rfile.read(size));project=validate(body['project'])
   if endpoint=='/api/project':
    path=self.project_path();assert path.parent.name==project['menu_id']and path.stem==project['variant']
    saved,rev=save_project(project,path,body.get('base_revision'));return self.reply(200 if saved else 409,dict(saved=saved,revision=rev,storage=str(path),error=None if saved else'Another save exists. Reload it or export this draft before replacing it.'))
   if endpoint=='/api/restore-plate':
    from menu_workshop_pixels import restore_plate
    return self.reply(200,dict(project=restore_plate(project,body.get('up',6))))
   if endpoint=='/api/analyze':return self.reply(200,compile_project(project)[0])
   report,raw=export_zip(project)
   if raw is None:return self.reply(422,report)
   self.send_response(200);self.send_header('Content-Type','application/zip');self.send_header('Content-Disposition','attachment; filename="'+project['menu_id']+'-'+project['variant']+'-vdp.zip"');self.send_header('Content-Length',str(len(raw)));self.end_headers()
   try:self.wfile.write(raw)
   except (BrokenPipeError,ConnectionResetError):pass
  except (AssertionError,ValueError,KeyError,TypeError,IndexError)as e:return self.reply(400,dict(error=str(e)or'Invalid project'))
def main():
 p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8766);a=p.parse_args();assert 1024<=a.port<=65535 and(DELIVERY/'index.html').exists()
 host = str(IPv4Address(socket.INADDR_LOOPBACK))
 server = ThreadingHTTPServer((host, a.port), Handler)
 print(f'Menu workshop: http://{host}:{server.server_port}/', flush=True)
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:server.server_close()
if __name__=='__main__':main()
