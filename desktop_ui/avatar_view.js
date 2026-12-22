// Cuboids are transformed by the browser. The bridge only supplies the texture atlases.
const unit=8;
const poses={yaw:-.42,pitch:-.14,zoom:1};
const clamp=(value,min,max)=>Math.min(max,Math.max(min,value));
const node=className=>Object.assign(document.createElement('div'),{className});
const px=n=>`${n*unit}px`;
const xyz=(x,y,z)=>`translate3d(${px(x)},${px(y)},${px(z)})`;

function uv(u,v,w,h,d){
 return {
  right:[u,v+d,d,h],front:[u+d,v+d,w,h],left:[u+d+w,v+d,d,h],
  back:[u+d*2+w,v+d,w,h],top:[u+d,v,w,d],bottom:[u+d+w,v,w,d],
 };
}
const lighting={front:1.04,right:.8,left:.91,back:.86,top:1.16,bottom:.7};

function box(parent,{width:w,height:h,depth:d,shift=0,centerZ=0,origin,expand=0,legacy=false,mirror=false,cape=false}){
 const group=node('voxel-box'), texture=uv(...origin,w,h,d);
 group.style.transform=xyz(0,shift,centerZ);
 parent.append(group);
 const x=w/2+expand,y=h/2+expand,z=d/2+expand;
 const faces={
  front:[2*x,2*y,-x,-y,z,''],back:[2*x,2*y,x,-y,-z,' rotateY(180deg)'],
  right:[2*z,2*y,-x,-y,-z,' rotateY(-90deg)'],left:[2*z,2*y,x,-y,z,' rotateY(90deg)'],
  top:[2*x,2*z,-x,-y,-z,' rotateX(90deg)'],bottom:[2*x,2*z,-x,y,z,' rotateX(-90deg)'],
 };
 for(const [side,[fw,fh,fx,fy,fz,rotation]] of Object.entries(faces)){
  const face=node('voxel-face'), art=node(cape?'voxel-pixels cape-pixels':'voxel-pixels');
  const source=mirror?({right:'left',left:'right'}[side]||side):side;
  const [u,v,tw,th]=texture[source], sx=fw/tw,sy=fh/th;
  face.style.width=px(fw);face.style.height=px(fh);face.style.transform=xyz(fx,fy,fz)+rotation;
  art.style.backgroundSize=`${px(64*sx)} ${px((legacy||cape?32:64)*sy)}`;
  art.style.backgroundPosition=`-${px(u*sx)} -${px(v*sy)}`;
  art.style.filter=`brightness(${lighting[side]})`;
  if(mirror)art.style.transform='scaleX(-1)';
  face.append(art);group.append(face);
 }
}

function makeRig({skin,cape,slim,legacy}){
 const model=node('voxel-model');
 model.style.setProperty('--skin-image',`url("${skin}")`);
 if(cape)model.style.setProperty('--cape-image',`url("${cape}")`);
 const arm=!legacy&&slim?3:4;
 // Attach each moving part to its shoulder or hip, not to the center of the limb.
 const parts=[
  ['head',0,-8,8,8,8,-4,[0,0],[32,0]],
  ['body',0,-8,8,12,4,6,[16,16],[16,32]],
  ['arm-right',-4-arm/2,-7,arm,12,4,5,[40,16],[40,32]],
  ['arm-left',4+arm/2,-7,arm,12,4,5,[32,48],[48,48],[40,16]],
  ['leg-right',-2,4,4,12,4,6,[0,16],[0,32]],
  ['leg-left',2,4,4,12,4,6,[16,48],[0,48],[0,16]],
 ];
 for(const [name,x,y,width,height,depth,shift,origin,outer,legacyOrigin] of parts){
  const joint=node('voxel-joint'),part=node(`voxel-part voxel-${name}`);
  joint.style.transform=xyz(x,y,0);joint.append(part);model.append(joint);
  box(part,{width,height,depth,shift,origin:legacy&&legacyOrigin||origin,legacy,mirror:Boolean(legacy&&legacyOrigin)});
  if(!legacy||name==='head')box(part,{width,height,depth,shift,origin:outer,legacy,expand:name==='head'?.45:.24});
 }
 if(cape){
  const joint=node('voxel-joint'),part=node('voxel-part voxel-cape');
  joint.style.transform=xyz(0,-8,-2.6);joint.append(part);model.append(joint);
  box(part,{width:10,height:16,depth:1,shift:8,origin:[0,0],cape:true});
 }
 return model;
}

export class AvatarView {
 constructor(root,pose={}){
  this.root=root;this.pose={...poses,...pose};this.frame=0;this.fit=1;this.drag=null;
  this.controller=new AbortController();
  this.zoom=node('voxel-zoom');this.camera=node('voxel-camera');this.zoom.append(this.camera);
  this.zoom.setAttribute('aria-hidden','true');root.append(this.zoom);
  this.resize=new ResizeObserver(([{contentRect:{width,height}}])=>{
   this.zoom.classList.remove('ease-camera');
   this.fit=Math.min((height-26)/(32*unit),(width-38)/(23*unit));this.update();
  });
  this.resize.observe(root);
  this.visible=false;
  this.intersect=new IntersectionObserver(([entry])=>{
   this.visible=entry.isIntersecting;this.visibility();
  });
  this.intersect.observe(root);
  const on=(target,name,handler,options={})=>target.addEventListener(name,handler,{...options,signal:this.controller.signal});
  on(document,'visibilitychange',()=>this.visibility());
  on(root,'pointerdown',e=>{
   if(e.button!==0||this.drag)return;
   this.camera.classList.remove('ease-camera');
   this.drag={id:e.pointerId,x:e.clientX,y:e.clientY};root.setPointerCapture(e.pointerId);
  });
  on(root,'pointermove',e=>{
   if(this.drag?.id!==e.pointerId)return;
   this.orbit((e.clientX-this.drag.x)*.014,(e.clientY-this.drag.y)*-.01);
   this.drag.x=e.clientX;this.drag.y=e.clientY;
  });
  for(const name of ['pointerup','pointercancel','lostpointercapture'])on(root,name,e=>{if(this.drag?.id===e.pointerId)this.drag=null;});
  on(root,'wheel',e=>{
   if(e.ctrlKey)return;
   e.preventDefault();this.scaleBy(-e.deltaY*.0012*(e.deltaMode===1?16:e.deltaMode===2?180:1));
  },{passive:false});
  on(root,'keydown',e=>{
   const keys={ArrowLeft:()=>this.orbit(-.18,0),ArrowRight:()=>this.orbit(.18,0),
    ArrowUp:()=>this.orbit(0,-.12),ArrowDown:()=>this.orbit(0,.12),'+':()=>this.scaleBy(.1),'=':()=>this.scaleBy(.1),
    '-':()=>this.scaleBy(-.1),Home:()=>this.reset()};
   if(Object.hasOwn(keys,e.key)){e.preventDefault();keys[e.key]();}
  });
  this.update();
 }
 load(textures){
  this.camera.replaceChildren(makeRig(textures));this.root.dataset.ready='true';
 }
 orbit(yaw,pitch){
  if(!this.drag)this.camera.classList.add('ease-camera');
  this.pose.yaw+=yaw;
  this.pose.pitch=clamp(this.pose.pitch+pitch,-1.05,.75);
  this.update();
 }
 scaleBy(delta){
  this.zoom.classList.add('ease-camera');
  this.pose.zoom=clamp(this.pose.zoom+delta,.66,1.42);
  this.update();
 }
 reset(){
  // Return by the shortest arc, even after several full turns.
  const turn=2*Math.PI,turns=Math.round((this.pose.yaw-poses.yaw)/turn);
  Object.assign(this.pose,poses,{yaw:poses.yaw+turns*turn});
  this.camera.classList.add('ease-camera');
  this.zoom.classList.add('ease-camera');
  this.update();
 }
 walk(playing){this.root.dataset.walking=String(playing);}
 visibility(){this.root.dataset.visible=String(this.visible&&!document.hidden);}
 update(){
  if(this.frame)return;
  this.frame=requestAnimationFrame(()=>{
   this.frame=0;
   this.zoom.style.transform=`scale(${Math.max(.1,this.fit)*this.pose.zoom})`;
   this.camera.style.transform=`rotateX(${this.pose.pitch}rad) rotateY(${this.pose.yaw}rad)`;
  });
 }
 dispose(){
  this.controller.abort();this.resize.disconnect();this.intersect.disconnect();cancelAnimationFrame(this.frame);
  this.zoom.remove();delete this.root.dataset.ready;
 }
}
