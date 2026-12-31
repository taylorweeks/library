"use strict";
// Motion blur, on the graphics card. A camera that films with its shutter open for a while melts everything that happens meanwhile into one picture.
// Here it's worked out: where each bit of the picture has gone by the next one, and then the moments in between, melted together.
const HEAD = "#version 300 es\nprecision highp float;precision highp int;precision highp sampler2D;out vec4 o;uniform sampler2D a,b,f;uniform vec2 size;uniform int level;uniform float open;\n";
// How well two places fit, a bit around each compared, at one of the smaller sizes of the pictures.
const FIT = `float unit;
float fit(vec2 p,vec2 v){float s=0.;for(int y=-2;y<=2;y++)for(int x=-2;x<=2;x++){vec2 q=p+vec2(x,y)*unit;s+=abs(textureLod(a,(q-v*.5)/size,float(level)).r-textureLod(b,(q+v*.5)/size,float(level)).r);}return s/25.;}`;
// First very small, everywhere up to 256 pixels away. Then, bigger and bigger, what was found is made more exact.
const LOOK = `${HEAD}${FIT}uniform bool first;
void main(){unit=float(1<<level);vec2 p=gl_FragCoord.xy*unit,best=vec2(0);float least=fit(p,best)-.004;
if(first){for(int y=-8;y<=8;y++)for(int x=-8;x<=8;x++){vec2 v=vec2(x,y)*unit;float c=fit(p,v)+length(v)*.00002;if(c<least){least=c;best=v;}}}
else{vec2 t=1./vec2(textureSize(f,0)),u=p/size;for(int i=0;i<9;i++){vec2 v=textureLod(f,u+vec2(i%3-1,i/3-1)*t,0.).xy;float c=fit(p,v);if(c<least){least=c;best=v;}}}
for(float s=1.;s>.2;s*=.5){vec2 m=best;for(int i=0;i<9;i++){vec2 v=m+vec2(i%3-1,i/3-1)*unit*s;float c=fit(p,v);if(c<least){least=c;best=v;}}}
o=vec4(best,max(least,0.),1);}`;
// The one of nine neighbors that's most like the others: single mistakes go.
const CALM = `${HEAD}void main(){ivec2 p=ivec2(gl_FragCoord.xy),m=textureSize(f,0)-1;vec3 n[9];for(int i=0;i<9;i++)n[i]=texelFetch(f,clamp(p+ivec2(i%3-1,i/3-1),ivec2(0),m),0).xyz;
float least=1e9;vec3 best=n[4];for(int i=0;i<9;i++){float s=0.;for(int j=0;j<9;j++)s+=distance(n[i].xy,n[j].xy);if(s<least){least=s;best=n[i];}}o=vec4(best,1);}`;
// Four points of one plane (brightness, or one of the two colors) go into each pixel, so that what's read back is the plane itself.
const MELT = `${HEAD}uniform sampler2D c,d;uniform float wide;
float melt(vec2 u){vec3 w=textureLod(f,u,0.).xyz;vec2 v=w.xy;vec2 t=1./size;float still=0.;for(int i=0;i<9;i++){vec2 q=u+vec2(i%3-1,i/3-1)*t;still=max(still,abs(textureLod(a,q,0.).r-textureLod(b,q,0.).r));}
float sure=(1.-smoothstep(.07,.14,w.z))*smoothstep(.006,.014,still);if(sure<=0.)return textureLod(c,u,0.).r;
int n=int(clamp(length(v)*open*.5,4.,40.));float s=0.;for(int i=0;i<n;i++){float t=(float(i)+.5)/float(n)*open;s+=mix(textureLod(c,u-v*t/size,0.).r,textureLod(d,u+v*(1.-t)/size,0.).r,t);}
return mix(textureLod(c,u,0.).r,s/float(n),sure);}
void main(){vec2 p=vec2((gl_FragCoord.x-.5)*4.+.5,gl_FragCoord.y);vec2 z=vec2(wide,wide*size.y/size.x);o=vec4(melt(p/z),melt((p+vec2(1,0))/z),melt((p+vec2(2,0))/z),melt((p+vec2(3,0))/z));}`;

export function blurrer(w, h, open) {
  const g = new OffscreenCanvas(4, 4).getContext("webgl2", { antialias: false, powerPreference: "high-performance" });
  if (!g || !g.getExtension("EXT_color_buffer_float")) throw new Error("Motion blur needs a graphics card that this computer doesn't have.");
  const program = (code) => {
    const p = g.createProgram();
    for (const [type, text] of [[g.VERTEX_SHADER, "#version 300 es\nvoid main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0,1);}"], [g.FRAGMENT_SHADER, code]]) { const s = g.createShader(type); g.shaderSource(s, text); g.compileShader(s); g.attachShader(p, s); }
    g.linkProgram(p); if (!g.getProgramParameter(p, g.LINK_STATUS)) throw new Error("This graphics card can't make motion blur.");
    const at = {}; for (const n of ["a", "b", "c", "d", "f", "size", "level", "open", "first", "wide"]) at[n] = g.getUniformLocation(p, n); return { p, at };
  };
  const texture = (iw, ih, kind, small) => { const t = g.createTexture(); g.bindTexture(g.TEXTURE_2D, t); g.texStorage2D(g.TEXTURE_2D, small ? 6 : 1, kind, iw, ih); for (const [n, v] of [[g.TEXTURE_MIN_FILTER, small ? g.LINEAR_MIPMAP_NEAREST : g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_2D, n, v); return t; };
  const target = (iw, ih, kind) => { const t = texture(iw, ih, kind), b = g.createFramebuffer(); g.bindFramebuffer(g.FRAMEBUFFER, b); g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.TEXTURE_2D, t, 0); return { t, b, w: iw, h: ih }; };
  const look = program(LOOK), calm = program(CALM), melt = program(MELT), planes = [[w, h], [w / 2, h / 2], [w / 2, h / 2]];
  const picture = () => planes.map(([iw, ih], i) => texture(iw, ih, g.R8, !i)), steps = [5, 4, 3, 2].map((l) => ({ l, ...target(Math.ceil(w / 2 ** l), Math.ceil(h / 2 ** l), g.RGBA16F) })), calmed = target(steps[3].w, steps[3].h, g.RGBA16F);
  const outs = planes.map(([iw, ih]) => target(iw / 4, ih, g.RGBA8)); let now = picture(), next = picture();
  g.pixelStorei(g.UNPACK_ALIGNMENT, 1); g.pixelStorei(g.PACK_ALIGNMENT, 1); g.bindVertexArray(g.createVertexArray());
  const put = (into, data) => { let at = 0; planes.forEach(([iw, ih], i) => { g.bindTexture(g.TEXTURE_2D, into[i]); g.texSubImage2D(g.TEXTURE_2D, 0, 0, 0, iw, ih, g.RED, g.UNSIGNED_BYTE, data.subarray(at, at + iw * ih)); if (!i) g.generateMipmap(g.TEXTURE_2D); at += iw * ih; }); };
  const run = ({ p, at }, to, given, more = {}) => {
    g.useProgram(p); g.bindFramebuffer(g.FRAMEBUFFER, to.b); g.viewport(0, 0, to.w, to.h); g.uniform2f(at.size, w, h);
    Object.entries(given).forEach(([n, t], i) => { g.activeTexture(g.TEXTURE0 + i); g.bindTexture(g.TEXTURE_2D, t); g.uniform1i(at[n], i); }); g.activeTexture(g.TEXTURE0);
    for (const n of ["level", "first"]) if (n in more) g.uniform1i(at[n], more[n]); for (const n of ["open", "wide"]) if (n in more) g.uniform1f(at[n], more[n]);
    g.drawArrays(g.TRIANGLES, 0, 3);
  };
  return {
    first(data) { put(now, data); },
    // The picture before `data`, with its shutter open until `data`.
    step(data, into) {
      put(next, data);
      steps.forEach((s, i) => run(look, s, { a: now[0], b: next[0], ...(i && { f: steps[i - 1].t }) }, { level: s.l, first: i ? 0 : 1 }));
      run(calm, calmed, { f: steps[3].t }); let at = 0;
      outs.forEach((to, i) => { run(melt, to, { a: now[0], b: next[0], c: now[i], d: next[i], f: calmed.t }, { open, wide: planes[i][0] }); const size = planes[i][0] * planes[i][1]; g.readPixels(0, 0, to.w, to.h, g.RGBA, g.UNSIGNED_BYTE, into.subarray(at, at + size)); at += size; });
      [now, next] = [next, now]; if (g.isContextLost()) throw new Error("The graphics card stopped. Try again.");
    },
    end() { g.getExtension("WEBGL_lose_context")?.loseContext(); },
  };
}
