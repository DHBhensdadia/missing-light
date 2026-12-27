// All shapes, lighting and motion are evaluated locally.
function makeLight(canvas) {
  const gl = canvas.getContext("webgl2", {
    alpha: false,
    antialias: false,
    powerPreference: "default",
    depth: true,
  });
  if (!gl) throw Error("WebGL 2 unavailable");
  const hdr =
    gl.getExtension("EXT_color_buffer_float") &&
    gl.getExtension("OES_texture_float_linear");
  const { PI, sin, cos, abs } = Math,
    TAU = 2 * PI;
  let W,
    H,
    targets,
    seed = 3959;
  const rnd = () =>
    (seed = (Math.imul(1664525, seed) + 1013904223) >>> 0) / 4294967296;
  function shader(type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, "#version 300 es\nprecision highp float;\n" + src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS))
      throw Error(gl.getShaderInfoLog(s));
    return s;
  }
  function program(v, f) {
    const p = gl.createProgram();
    gl.attachShader(p, shader(gl.VERTEX_SHADER, v));
    gl.attachShader(p, shader(gl.FRAGMENT_SHADER, f));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS))
      throw Error(gl.getProgramInfoLog(p));
    p.u = {};
    for (let i = 0; i < gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS); i++) {
      let { name } = gl.getActiveUniform(p, i);
      p.u[name] = gl.getUniformLocation(p, name);
    }
    return p;
  }
  const vert = `
out vec2 uv;
void main(){uv=vec2(gl_VertexID==1?2.0:0.0,gl_VertexID==2?2.0:0.0);gl_Position=vec4(uv*2.-1.,0.,1.);}`;
  const common = `
uniform vec2 res,center;
uniform float t,scale,aspect,gap,turn,roll,flash,tone,trace,cut;
uniform vec2 aim;
const float pi=3.141592653589793, tau=6.283185307179586;
float sat(float x){return clamp(x,0.,1.);}
float gauss(float x){return exp(-x*x);}
mat2 rot(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
float hash(vec2 x){
vec3 p=fract(x.xyx*vec3(.1031,.1030,.0973));p+=dot(p,p.yzx+33.33);return fract((p.x+p.y)*p.z);
}
float noise(vec2 p){
vec2 u=floor(p),f=fract(p);f=f*f*(3.-2.*f);
return mix(mix(hash(u),hash(u+vec2(1,0)),f.x),mix(hash(u+vec2(0,1)),hash(u+1.),f.x),f.y);}
float cloud(vec2 p){
float a=0.;
for(int i=0;i<5;i++){a+=noise(p)*exp2(-1.-float(i));p=mat2(1.6,1.2,-1.2,1.6)*p+3.;}
return a;}
vec3 world(vec3 p){
p.xz=rot(turn)*p.xz;
p.xy=rot(roll)*p.xy;
return p;}
vec4 proj(vec3 p){
float z=1.-p.z/7.6;
return vec4((center*2.-1.)*z+p.xy*vec2(1./aspect,1.)*2.*scale,-p.z*.124,z);}
vec2 plane(vec2 u){return (u-center)*vec2(aspect,1.)/scale;}
vec3 spectrum(float x){return .54+.46*cos(tau*(vec3(.04,.32,.62)-x));}
const vec3 amber=vec3(1.,.38,.105),ice=vec3(.42,.68,1.);
`;
  const sky = program(
    vert,
    common +
      `
in vec2 uv;out vec4 frag;
void main(){
vec2 p=plane(uv);
vec2 q=rot(-roll)*p;
float r=length(p);
float glow=gauss(length((p-vec2(.45,.69))*vec2(.46,.78)));
vec3 color=vec3(.0014,.0021,.0035)+glow*vec3(.021,.035,.060);
vec2 v=p*vec2(.6,1.1)+vec2(t*.012,-t*.013);
float vapor=cloud(v+cloud(v*1.7+2.)*.9);
float l=pow(max(0.,vapor),2.);
color+=l*(.095*ice*glow+.016*vec3(.54,.54,.8));
float shaft=q.y+.16*sin(1.2*q.x+t*.08);
color+=ice*gauss(shaft/.28)*gauss(q.x*.38)*(.014+.08*l);
color+=vec3(.32,.45,.85)*gauss((q.y+.03)*1.6)*gauss(q.x*.47)*.045;
color+=amber*.055*gauss(length((p-vec2(-.9,-.66))*vec2(.76,1.6)))*l;
color+=ice*.006*gauss(r*.25);
color*=.72;
frag=vec4(color,1.);
}`,
  );
  const meshV =
    common +
    `
layout(location=0)in vec3 pos;
layout(location=1)in vec3 norm;
layout(location=2)in vec4 inf;
layout(location=3)in vec2 cord;
out vec3 P,N,O;
out vec2 st;
flat out float mat,ident;
void main(){
vec3 p=pos,n=norm;mat=inf.x;ident=inf.w;st=cord;
float spin=inf.z*t*.093;
float deploy=inf.y;
float split=gap;
split+=.024*sin(t*.85-2.85*deploy)*smoothstep(.0,.46,gap);
p.z+=deploy*split;
if(mat==5.||mat==7.){
float offset=sin(ident*6.+t*.65)*.032+.05;
p.xy+=normalize(p.xy)*offset;
p.z+=.056*sin(ident*6.+t*.92);
}
p.xy=rot(spin)*p.xy;
n.xy=rot(spin)*n.xy;
O=pos;N=world(n);P=world(p);
gl_Position=proj(P);
}`;
  const meshF =
    common +
    `
uniform sampler2D ink;
in vec3 P,N,O;in vec2 st;flat in float mat,ident;
out vec4 frag;
float panel(vec3 d,vec3 a,float sharp){return pow(max(dot(d,normalize(a)),0.),sharp);}
vec3 studio(vec3 d,float k){
float up=d.y+.08*d.x;
vec3 c=mix(vec3(.006,.009,.018),vec3(.22,.316,.46),smoothstep(-.52,.85,up)*.69);
c+=vec3(.55,.68,.95)*panel(d,vec3(-.4,.8,-.75),6.)*.66;
c+=vec3(2.4,3.1,4.)*panel(d,vec3(.68,1.,.14),18.);
c+=vec3(2.,1.44,1.05)*panel(d,vec3(-.94,-.19,.3),32.);
c+=vec3(.48,.77,1.)*panel(d,vec3(0.,-.75,-.9),13.)*.39;
c+=vec3(1.2,.45,.19)*panel(d,vec3(.48,-.67,.8),34.);
float strip=d.x*.68+d.z*.49+.11;
c+=vec3(2.,2.4,3.)*gauss(strip*(38.-24.*k))*smoothstep(.24,.89,d.y);
c+=vec3(.45,.82,1.)*gauss((strip-.115)*(67.-30.*k))*max(0.,d.y);
c+=vec3(1.75,1.13,.66)*gauss((d.y-.14*d.z+.23)*(65.-25.*k))*smoothstep(.05,.83,-d.x);
c+=vec3(1.5,2.,3.)*gauss((d.y-d.x*.18-.28)*(41.-24.*k))*smoothstep(-.04,.8,d.z);
c*=1.-.84*smoothstep(.33,.4,d.z)*gauss((d.x-.4)*6.);
return c;
}
void main(){
// Remove the near shell in section view. Plane follows the optical axis.
float front=dot(P,world(vec3(1.,0.,0.)))*sign(sin(turn));
if(mat!=12.&&front>1.74-1.72*cut)discard;
vec3 n=normalize(N),V=normalize(vec3(0,0,7.6)-P);
if(dot(n,V)<0.)n=-n;
float nv=sat(dot(n,V)),fr=pow(1.-nv,3.);
vec3 h=reflect(-V,n);
float a=st.x,r=length(O.xy);
float grain=hash(gl_FragCoord.xy);
float stria=noise(vec2(a*13.,(O.z+r)*780.));
float polish=mat==1.?1.:.3;
float jitter=(stria-.5)*.017+(grain-.5)*.009;
vec3 env=studio(normalize(h+vec3(jitter)),polish);
float wave=gauss((flash-.43-.14*dot(P,world(vec3(0.,0.,1.))))*8.);
vec3 light=normalize(-P);
float dist=length(P);
float lam=max(0.,dot(n,light));float flare=panel(h,light,34.);
float inside=pow(sat(1.-dist*.39),1.5);
vec3 back=mix(vec3(1.,.48,.17),vec3(.48,.74,1.),sat(.57+P.y));
vec3 shine=(lam*.25+flare*3.)*back*(.08+inside*.74);
vec3 c=env*vec3(.31,.34,.39)+shine;
if(mat==1.||mat==6.){
float brush=.8+.2*stria;
c=(env*vec3(.045,.054,.066)+vec3(.009,.013,.02)+shine*.36)*brush;
c+=env*fr*.26;
if(mat==6.){
float stripe=sin(a*tau*252.);
c*=.78+.22*stripe;c+=.05*max(stripe,0.)*env;}
}
if(mat==2.)c=env*vec3(.86,.39,.125)+shine*vec3(1.3,.47,.13);
if(mat==3.)c=(.68+sin(ident+t*1.2)*.12)*vec3(2.9,1.38,.43);
if(mat==4.)c=ice*1.8;
if(mat==8.||mat==9.){
float mark=texture(ink,vec2(a,st.y)).r;
c=mix(c*.21+vec3(.008,.012,.021),vec3(.67,.76,.84)+shine+env*.19,mark);}
if(mat==10.)c=.36*env*vec3(.5,.63,.83)+shine*.58;
if(mat==5.||mat==7.){
float idx=ident/91.;
vec3 spectral=mix(ice,spectrum(.32+h.x*.19+sin(a*42.+t*.38)*.08+fr*.35)*vec3(.73,.91,1.24),.63);
vec3 T=refract(-V,n,.66);
float edge=min(min(st.x,1.-st.x),min(st.y,1.-st.y));
float line=1.-smoothstep(.003,.045,edge);
float glint=panel(h,vec3(.46,.56,.39),18.);
float sweep=pow(.5+.5*sin(ident*.089*2.+t*.95),12.);
vec3 thin=studio(T,.1)*spectral;
spectral+=spectrum(.55+ident*.032-t*.063)*pow(max(0.,sin(ident*.205+t*.4)),6.)*.75;
c=env*(.028+fr*.85)*spectral+shine*.10+thin*.058;
c+=line*(.035+.29*max(0.,P.y)+sweep*.72)*spectral;
c+=spectral*sweep*.23+spectral*.006;
c*=.32+.18*sin(ident*.37+t*.83)+wave*.62;
if(mat==7.)c=c*vec3(1.,.78,.55)+.005*amber;
}
if(mat==11.){
float v=sin(t*.24+9.*r);
vec3 film=.50+.5*spectrum(.12+n.x*.27+v*.031+P.y*.16);
c=env*film*(.027+.92*fr)+shine*.07+film*.005;
c+=film*vec3(.44,.25,.08)*wave*gauss((r-.63)*6.);
float orbit=sat(.5+.5*sin(t*.52+P.y*2.7-r*2.6+P.x*.96 ));
c+=pow(orbit,12.)*spectrum(.32+P.y*.36+P.x*.2+t*.05)*vec3(.020,.043,.071);
}
if(mat!=11.)c+=wave*amber*(.04+.14*fr);
c*=.94+.12*grain;
if(mat!=12.)c*=1.-.54*cut;
if(mat!=11.&&mat!=12.)c+=cut*amber*.79*gauss((front-(1.74-1.72*cut))*110.);
if(mat==12.){
vec2 face=O.xy/.65+.5;
vec2 coord=abs(fract(face*32.)-.5);
float border=max(abs(O.x),abs(O.y));
float seam=smoothstep(.36,.49,max(coord.x,coord.y));
vec3 die=mix(vec3(.029,.08,.16),vec3(.18,.34,.38),.5+.5*sin(8.*P.y+P.x*3.+t*.24));
c=die*(1.-.8*seam)*(.51+.45*nv)+env*.06;
if(border>.288)c=vec3(.47,.21,.061)*(.12+nv)+env*.46;
if(border>.309)c=env*.24+vec3(.014);
c+=(ice+vec3(.45,.18,.01))*gauss(length(O.xy)*16.)*(.02+trace*2.);
}
frag=vec4(c,(mat==5.||mat==7.)?.27:(mat==11.?.18:1.));
}`;
  const metal = program(meshV, meshF);

  const attr = (loc, s, stride, o) => {
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc, s, gl.FLOAT, false, stride * 4, o * 4);
  };
  function vao(data) {
    const v = gl.createVertexArray();
    gl.bindVertexArray(v);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(data), gl.STATIC_DRAW);
    return v;
  }
  let buf = [],
    layers = [];
  function seal(glass = false) {
    let v = vao(buf);
    attr(0, 3, 12, 0);
    attr(1, 3, 12, 3);
    attr(2, 4, 12, 6);
    attr(3, 2, 12, 10);
    layers.push({ v, count: buf.length / 12, glass });
    buf = [];
  }
  function lathe(
    profile,
    kind = 0,
    split = 0,
    speed = 0,
    seg = 208,
    start = 0,
    span = TAU,
    id = 0,
  ) {
    for (let j = 1; j < profile.length; j++) {
      const [r, z] = profile[j - 1],
        [s, q, m = kind] = profile[j],
        len = Math.hypot(q - z, s - r);
      if (!len) continue;
      const k = (q - z) / len,
        b = (r - s) / len;
      for (let i = 0; i < seg; i++) {
        const point = (index, f) => {
          const a = start + (span * index) / seg,
            C = cos(a),
            S = sin(a),
            R = f ? s : r;
          buf.push(
            C * R,
            S * R,
            f ? q : z,
            C * k,
            S * k,
            b,
            m,
            split,
            speed,
            id,
            a / TAU,
            f,
          );
        };
        point(i, 0);
        point(i + 1, 0);
        point(i, 1);
        point(i + 1, 0);
        point(i + 1, 1);
        point(i, 1);
      }
    }
  }
  function ring(
    z,
    r,
    w,
    h,
    mat,
    d,
    spin = 0,
    bevel = 0.004,
    outer = mat,
    face = mat,
  ) {
    const R = r + w,
      l = z - h / 2,
      k = z + h / 2,
      B = Math.min(bevel, h * 0.43, w * 0.43);
    lathe(
      [
        [r + B, l],
        [R - B, l, face],
        [R, l + B, 0],
        [R, k - B, outer],
        [R - B, k, 0],
        [r + B, k, face],
        [r, k - B, 0],
        [r, l + B, mat],
        [r + B, l, 0],
      ],
      mat,
      d,
      spin,
    );
  }
  function ticks(count, z, r1, r2, mat, d, speed, w = 0.22) {
    for (let i = 0; i < count; i++)
      lathe(
        [
          [r1, z],
          [r2 + (i % 5 === 0 ? 0.035 : 0), z],
        ],
        mat,
        d,
        speed,
        1,
        (TAU * i) / count,
        (w * TAU) / count,
        i,
      );
  }
  // Objective and calibrated traveller
  ring(0.763, 1.017, 0.132, 0.132, 1, 0.71, 0.43, 0.011, 6, 8);
  ring(0.765, 1.15, 0.014, 0.072, 2, 0.71);
  ring(0.828, 1.157, 0.017, 0.009, 0, 0.71);
  ring(0.831, 1.01, 0.007, 0.007, 0, 0.71);
  ring(0.712, 0.987, 0.016, 0.033, 2, 0.71);
  ring(0.688, 0.978, 0.012, 0.014, 3, 0.71);
  ring(0.672, 1.02, 0.086, 0.023, 0, 0.71);
  ring(0.628, 1.05, 0.042, 0.037, 1, 0.71, -0.8, 0.004, 6);
  ring(0.595, 1.055, 0.012, 0.018, 2, 0.71);
  ring(0.54, 1.07, 0.012, 0.014, 0, 0.71);
  ring(0.935, 1.06, 0.009, 0.012, 0, 0.8);
  ring(1.013, 1.01, 0.045, 0.033, 1, 0.9, -0.47, 0.004, 6);
  ticks(144, 1.032, 1.015, 1.032, 0, 0.9, -0.47);
  ticks(12, 1.033, 1.008, 1.04, 3, 0.9, -0.47, 0.096);
  ring(1.047, 1.023, 0.005, 0.008, 2, 0.9);
  ring(1.146, 0.924, 0.009, 0.017, 0, 1);
  ring(1.32, 0.847, 0.013, 0.024, 0, 1.18);
  ring(1.335, 0.846, 0.006, 0.008, 2, 1.18);
  ring(1.436, 0.69, 0.007, 0.008, 0, 1.33);
  ring(1.49, 0.674, 0.003, 0.003, 4, 1.33);
  ring(-0.058, 1.136, 0.073, 0.07, 1, -0.24, 0.52, 0.008, 6);
  ring(-0.017, 1.147, 0.046, 0.012, 0, -0.24);
  ring(-0.096, 1.13, 0.038, 0.018, 2, -0.24);
  ring(-0.064, 1.126, 0.012, 0.009, 4, -0.24);
  ring(-0.182, 1.116, 0.036, 0.026, 10, -0.32);
  ring(-0.29, 1.182, 0.008, 0.009, 0, -0.4);
  ring(-0.336, 1.199, 0.007, 0.008, 0, -0.42);
  ring(-0.732, 1.196, 0.095, 0.126, 1, -0.72, -0.38, 0.008, 6, 9);
  ring(-0.812, 1.188, 0.091, 0.009, 0, -0.72);
  ring(-0.65, 1.202, 0.018, 0.016, 2, -0.72);
  ring(-0.672, 1.285, 0.018, 0.022, 0, -0.72);
  ring(-0.745, 1.29, 0.006, 0.008, 2, -0.72);
  ring(-0.901, 1.176, 0.027, 0.046, 10, -0.83);
  ring(-0.925, 1.177, 0.008, 0.008, 4, -0.83);
  ring(-0.96, 1.169, 0.006, 0.01, 0, -0.85);
  ring(-1.167, 1.068, 0.014, 0.025, 0, -1.08);
  ring(-1.214, 1.052, 0.016, 0.014, 2, -1.08);
  ring(-1.385, 0.87, 0.056, 0.038, 1, -1.23, 0.36, 0.004, 6);
  ring(-1.413, 0.871, 0.008, 0.014, 0, -1.23);
  ring(-1.53, 0.762, 0.012, 0.018, 10, -1.38);
  ring(-1.734, 0.57, 0.008, 0.022, 2, -1.55);
  ring(-1.752, 0.567, 0.004, 0.004, 4, -1.55);
  // Tiny mechanical ribs on two collars
  function facet(i, count, r, z, dr, dz, w, kind, d, speed, lean = 0) {
    const a = (TAU * i) / count,
      C = cos(a),
      S = sin(a);
    function put(x, y, v, n, b, t, u1, v1) {
      let X = r + x * dr,
        Y = y * w + (v - 0.5) * lean,
        Z = z + v * dz;
      buf.push(
        C * X - S * Y,
        S * X + C * Y,
        Z,
        C * n - S * b,
        S * n + C * b,
        t,
        kind,
        d,
        speed,
        i,
        u1,
        v1,
      );
    }
    function face(p, q, k, N) {
      for (let [u, v] of [
        [0, 0],
        [1, 0],
        [0, 1],
        [0, 1],
        [1, 0],
        [1, 1],
      ]) {
        const X = p.map((x, j) => x + q[j] * u + k[j] * v);
        put(...X, ...N, u, v);
      }
    }
    for (let f = 0; f < 2; f++) {
      let s = 2 * f - 1;
      face([f, 0, 0], [0, 1, 0], [0, 0, 1], [s, 0, 0]);
      face([0, f, 0], [1, 0, 0], [0, 0, 1], [0, s, (-s * lean) / dz]);
      face([0, 0, f], [0, 1, 0], [1, 0, 0], [0, 0, s]);
    }
  }
  for (let i = 0; i < 144; i++)
    facet(i, 144, 1.147, 0.718, 0.014, 0.086, 0.017, 10, 0.71, 0.43);
  for (let i = 0; i < 108; i++)
    facet(i, 108, 1.289, -0.79, 0.011, 0.038, 0.029, 0, -0.72, -0.38);
  for (let i = 0; i < 12; i++)
    facet(i, 12, 1.163, 0.715, 0.019, 0.08, 0.018, 2, 0.71, 0.43);
  // Square detector at the equivalent on-axis focal plane, z = -1.94.
  for (const [x, y] of [
    [-1, -1],
    [-1, 1],
    [1, 1],
    [1, 1],
    [1, -1],
    [-1, -1],
  ])
    buf.push(
      x * 0.325,
      y * 0.325,
      -1.94,
      0,
      0,
      1,
      12,
      -1.71,
      0,
      0,
      0.5 + x * 0.5,
      0.5 + y * 0.5,
    );
  seal();
  for (let i = 0; i < 92; i++)
    facet(i, 92, 1.099, 0.031, 0.174, 0.398, 0.039, 5, 0.16, -0.83, 0.117);
  for (let i = 0; i < 80; i++)
    facet(i, 80, 1.075, -0.595, 0.187, 0.168, 0.038, 7, -0.49, 0.75, -0.09);
  seal(true);
  function lens(z, r, depth, k) {
    let prof = [];
    for (let i = 0; i <= 26; i++) {
      let u = i / 26;
      prof.push([r * u, z + depth * (1 - u * u)]);
    }
    lathe(prof, 11, k, 0, 128);
  }
  lens(1.313, 0.844, 0.132, 1.18);
  lens(-1.166, 1.067, -0.21, -1.08);
  lens(-0.012, 1.126, 0.14, -0.24);
  seal(true);
  // Engraving atlas made from typographic outlines and ruler divisions.
  const dial = document.createElement("canvas");
  dial.width = 4096;
  dial.height = 128;
  const c = dial.getContext("2d");
  c.fillStyle = "black";
  c.fillRect(0, 0, 4096, 128);
  c.fillStyle = "white";
  c.font = "500 24px Menlo,monospace";
  c.textAlign = "center";
  for (let i = 0; i < 360; i++) {
    let x = (i * 4096) / 360;
    c.fillRect(x - 1, 0, 2, i % 10 === 0 ? 52 : i % 5 === 0 ? 35 : 18);
    if (i % 10 === 0) c.fillText(String(i).padStart(3, "0"), x, 95);
  }
  let dialTex = gl.createTexture();
  gl.bindTexture(gl.TEXTURE_2D, dialTex);
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, dial);
  gl.generateMipmap(gl.TEXTURE_2D);
  gl.texParameteri(
    gl.TEXTURE_2D,
    gl.TEXTURE_MIN_FILTER,
    gl.LINEAR_MIPMAP_LINEAR,
  );

  const rays = program(
    common +
      `
out vec3 colour;
void main(){
int end=gl_VertexID%4;
float k=float(gl_VertexID/4)/6.;
float z=end==0?2.89:end==3?-1.94:0.;
float h=(k-.5)*.9;
gl_Position=proj(world(vec3(0.,end==3?0.:h,z)));
colour=mix(ice,vec3(1.,.61,.27),end==3?1.:.08)*.53*trace;
}`,
    `
in vec3 colour;out vec4 frag;
void main(){frag=vec4(colour,1.);}
`,
  );
  const pointProg = program(
    common +
      `
layout(location=0)in vec4 attr;
out vec3 light;
out float fuzzy;
void main(){
float i=attr.x,j=attr.y,k=attr.z,l=attr.w;
float a=t*(.15+.13*l)+i*tau;
float v=fract(j+t*(.085+.045*l));
float z=(v-.5)*6.9;
float pulse=sin(a*4.+z*3.+t*.4);
float h=abs(z)*.24+.62;
float y=(.21+.8*k)*h;
vec3 p=world(vec3(y*cos(a),y*sin(a),z));
float s=.57+1.23*pow(l,8.);
vec3 col=mix(ice,vec3(1.,.54,.24),sat(l*1.17-.33))*(.22+pow(k,3.));
float b=.52+.5*sin(t*(1.+j)+a*3.+l*15.);
float ct=.22+1.15*pow(b,3.);
if(i<.52){
float r=1.28+pow(k,4.)*.9;
p=world(vec3(r*cos(a*2.),r*sin(a*2.),(j-.5)*1.6+.14*pulse));
col*=.36+.74*k;
}else if(i>.88){
p=vec3((j-.5)*11.,(k-.5)*6.6,(l-.5)*8.);
p+=vec3(.16*sin(t*.16+i*210.),.04*cos(t*.42+p.x*2.),.45*sin(j+t*.15));p.xy+=aim*.14*p.z;
s=.36+.57*l;ct*=.39;
}else col*=.43*gauss(z*.42);
if(i>.52&&i<.79){
// Parallel rays, one equivalent optical plane and a common focus.
// No propagation through the exploded assembly.
float lane=min(6.,floor((i-.52)*7./.27));
float along=fract(j+t*.19);
float zp=mix(2.89,-1.94,along);
float radius=(lane/6.-.5)*.9*(1.-max(0.,-zp)/1.94);
p=world(vec3(0.,radius,zp));
float crest=gauss((along-fract(t*.42))*18.);
ct=(.051+.86*crest)*trace;
col=mix(ice,vec3(1.,.69,.31),smoothstep(.51,.96,along));
s=1.38+crest;
if(trace<.01){
p=world(vec3(1.07*cos(a),1.07*sin(a),.35*sin(j*6.28)+.75*sin(a)));
ct=.029*(.32+k);
}
}
gl_Position=proj(p);
fuzzy=smoothstep(1.,3.,p.z);
float unit=res.y/910.;
gl_PointSize=clamp((s*2.15+fuzzy*6.)*unit,1.1,14.);
light=col*ct*(1.-.8*fuzzy);
if(i<=.52||i>=.79)light*=1.-.84*cut;
}`,
    `
in vec3 light;in float fuzzy;out vec4 frag;
void main(){
vec2 p=gl_PointCoord-.5;float d=dot(p,p);frag=vec4(light*exp(-d*mix(21.,12.,fuzzy)),1.);
}`,
  );
  const points = [];
  for (let i = 0; i < 14190; i++) {
    points.push(rnd(), rnd(), rnd(), rnd());
  }
  const particleVAO = vao(points);
  attr(0, 4, 4, 0);
  const filter = program(
    vert,
    `
uniform sampler2D base;uniform vec2 off;in vec2 uv;out vec4 frag;
void main(){
vec3 c=texture(base,uv).rgb*.25;
c+=.25*(texture(base,uv+off*1.23).rgb+texture(base,uv-off*1.23).rgb);
c+=.125*(texture(base,uv+off*2.87).rgb+texture(base,uv-off*2.87).rgb);
frag=vec4(c,1.);
}`,
  );
  const mixdown = program(
    vert,
    common +
      `
uniform sampler2D base,nearB,midB,farB;
in vec2 uv;out vec4 frag;
vec3 film(vec3 x){
return pow(clamp((x*(2.51*x+.03))/(x*(2.43*x+.59)+.14),0.,1.),vec3(.454545));}
void main(){
vec2 cc=(uv-center)*vec2(aspect,1.);
vec2 dv=(uv-center)*(.0012+dot(cc,cc)*.0014);
vec3 x=vec3(texture(base,uv+dv).r,texture(base,uv).g,texture(base,uv-dv).b);
vec3 glow=texture(nearB,uv).rgb*.12+texture(midB,uv).rgb*.107+texture(farB,uv).rgb*.165;
x+=glow*smoothstep(.0,.35,length(cc)*2.+dot(x,vec3(.4)));
vec2 p=plane(uv);
float beam=gauss((p.y+.04*p.x)*190.);
x+=vec3(.021,.032,.051)*gauss(p.x*.65)*(beam+.16*gauss((p.y+.04*p.x)*21.))*trace;
float vignette=gauss(length((uv-vec2(.55,.54))*vec2(1.81,1.54)));
x*=.18+.88*vignette;
vec3 color=film(x*.84);
color+=vec3(.015,.019,.029);
float grain=hash(gl_FragCoord.xy+floor(t*8.)*13.)-.5;
color+=grain*.015;
float Y=dot(color,vec3(.2126,.7152,.0722));
float cool=max(0.,color.b-color.r);
float warm=max(0.,color.r-color.b);
vec3 slate=mix(color,vec3(Y),.16)+vec3(.01,.04,.02)*cool;
vec3 jade=mix(color,vec3(Y),.54)+vec3(-.22,.29,-.14)*cool+vec3(.32,.26,-.065)*warm;
vec3 violet=mix(color,vec3(Y),.33)+vec3(.44,-.21,.22)*cool+vec3(.19,-.02,.2)*warm;
color=mix(mix(slate,jade,min(1.,tone)),violet,max(0.,tone-1.));
frag=vec4(color,1.);
}`,
  );
  function target(w, h, depth = false) {
    let tex = gl.createTexture(),
      fb = gl.createFramebuffer();
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.texImage2D(
      gl.TEXTURE_2D,
      0,
      hdr ? gl.RGBA16F : gl.RGBA8,
      w,
      h,
      0,
      gl.RGBA,
      hdr ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE,
      null,
    );
    for (let param of [gl.TEXTURE_MAG_FILTER, gl.TEXTURE_MIN_FILTER])
      gl.texParameteri(gl.TEXTURE_2D, param, gl.LINEAR);
    for (let param of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T])
      gl.texParameteri(gl.TEXTURE_2D, param, gl.CLAMP_TO_EDGE);
    gl.bindFramebuffer(gl.FRAMEBUFFER, fb);
    gl.framebufferTexture2D(
      gl.FRAMEBUFFER,
      gl.COLOR_ATTACHMENT0,
      gl.TEXTURE_2D,
      tex,
      0,
    );
    let rb;
    if (depth) {
      rb = gl.createRenderbuffer();
      gl.bindRenderbuffer(gl.RENDERBUFFER, rb);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT24, w, h);
      gl.framebufferRenderbuffer(
        gl.FRAMEBUFFER,
        gl.DEPTH_ATTACHMENT,
        gl.RENDERBUFFER,
        rb,
      );
    }
    if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE)
      throw Error("Light buffer unavailable");
    return { w, h, tex, fb, rb };
  }
  function resize(w, h) {
    if (w === W && h === H) return;
    W = canvas.width = w;
    H = canvas.height = h;
    if (targets)
      for (let f of targets) {
        gl.deleteFramebuffer(f.fb);
        gl.deleteTexture(f.tex);
        if (f.rb) gl.deleteRenderbuffer(f.rb);
      }
    targets = [1, 2, 2, 5, 5, 14, 14].map((v, i) =>
      target(
        Math.max(1, Math.floor(w / v)),
        Math.max(1, Math.floor(h / v)),
        !i,
      ),
    );
  }
  function write(f) {
    gl.bindFramebuffer(gl.FRAMEBUFFER, f ? f.fb : null);
    gl.viewport(0, 0, f ? f.w : W, f ? f.h : H);
  }
  function bind(p, name, tex, s = 0) {
    gl.activeTexture(gl.TEXTURE0 + s);
    gl.bindTexture(gl.TEXTURE_2D, tex);
    gl.uniform1i(p.u[name], s);
  }
  function rect() {
    gl.bindVertexArray(null);
    gl.drawArrays(gl.TRIANGLES, 0, 3);
  }
  return function draw(params, w, h) {
    resize(w, h);
    params.res = [W, H];
    params.aspect = W / H;
    function set(p) {
      gl.useProgram(p);
      for (let k in params)
        if (p.u[k] != null) {
          const a = params[k];
          if (Array.isArray(a)) gl.uniform2fv(p.u[k], a);
          else gl.uniform1f(p.u[k], a);
        }
    }
    write(targets[0]);
    gl.disable(gl.DEPTH_TEST);
    gl.disable(gl.BLEND);
    gl.depthMask(true);
    gl.clear(gl.DEPTH_BUFFER_BIT);
    set(sky);
    rect();
    set(metal);
    bind(metal, "ink", dialTex);
    gl.enable(gl.DEPTH_TEST);
    for (let { v, count, glass } of layers) {
      if (glass) {
        gl.enable(gl.BLEND);
        gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
        gl.depthMask(false);
      }
      gl.bindVertexArray(v);
      gl.drawArrays(gl.TRIANGLES, 0, count);
    }
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.depthMask(false);
    if (params.trace > 0) {
      set(rays);
      gl.bindVertexArray(null);
      gl.drawArrays(gl.LINES, 0, 28);
    }
    set(pointProg);
    gl.bindVertexArray(particleVAO);
    gl.drawArrays(gl.POINTS, 0, points.length / 4);
    gl.disable(gl.BLEND);
    gl.disable(gl.DEPTH_TEST);
    gl.depthMask(true);
    gl.useProgram(filter);
    for (let i = 1; i < 7; i++) {
      const f = targets[i];
      write(f);
      bind(filter, "base", targets[i - 1].tex);
      gl.uniform2f(filter.u.off, i % 2 ? 1 / f.w : 0, i % 2 ? 0 : 1 / f.h);
      rect();
    }
    write();
    set(mixdown);
    ["base", "nearB", "midB", "farB"].forEach((k, i) =>
      bind(mixdown, k, targets[i * 2].tex, i),
    );
    rect();
  };
}
