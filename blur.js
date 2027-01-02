"use strict";
// Motion blur, on the graphics card. A camera that films with its shutter open for a while melts everything that happens meanwhile into one picture.
// Here it's worked out: where each bit of the picture goes by the next one, and then the moments in between, melted together.
const HEAD = "#version 300 es\nprecision highp float;precision highp int;precision highp sampler2D;out vec4 o;uniform sampler2D a,b,f;uniform vec2 size;uniform int level;\nbool gone(vec2 q){return q.x<0.||q.y<0.||q.x>1.||q.y>1.;}\n";
// All three planes in one picture, half as big: that's where movement is looked for.
const SMALL = `${HEAD}uniform sampler2D c,d;void main(){vec2 u=gl_FragCoord.xy*2./size;o=vec4(textureLod(a,u,0.).r,textureLod(c,u,0.).r,textureLod(d,u,0.).r,1);}`;
// Where each bit of `a` has gone in `b`, first at a very small size and then at bigger ones. What fits well counts, and so does what the neighbors
// say: on an even surface anything fits, and a movement all by itself is mostly a mistake. What would be outside of the picture isn't known, and
// that has to cost more than what really fits.
const LOOK = `${HEAD}uniform ivec2 reach;uniform float calm,jump;uniform int area;
vec2 p,near[8];float unit;
float fit(vec2 v){float s=0.,l=float(level-1);for(int y=-area;y<=area;y++)for(int x=-area;x<=area;x++){vec2 i=(p+vec2(x,y)*unit)/size,j=i+v/size;s+=gone(i)||gone(j)?.1:min(.3,dot(abs(textureLod(a,i,l).rgb-textureLod(b,j,l).rgb),vec3(1,1.5,1.5)));}return s/float((2*area+1)*(2*area+1));}
float odd(vec2 v){if(reach.x>0)return length(v)*.00002;float s=0.;for(int i=0;i<8;i++)s+=min(length(v-near[i])/unit,4.);return s*calm+length(v)*.0001;}
void main(){unit=float(1<<level);p=gl_FragCoord.xy*unit;vec2 best=vec2(0);float least=1e9;
if(reach.x>0){for(int y=-reach.y;y<=reach.y;y++)for(int x=-reach.x;x<=reach.x;x++){vec2 v=vec2(x,y)*unit;float c=fit(v)+odd(v);if(c<least){least=c;best=v;}}}
else{vec2 t=1./vec2(textureSize(f,0)),u=p/size;int n=0;for(int i=0;i<9;i++)if(i!=4)near[n++]=textureLod(f,u+vec2(i%3-1,i/3-1)*t,0.).xy;
best=textureLod(f,u,0.).xy;least=fit(best)+odd(best);for(int i=0;i<9;i++){if(i==4)continue;vec2 v=textureLod(f,u+vec2(i%3-1,i/3-1)*t*jump,0.).xy;float c=fit(v)+odd(v);if(c<least){least=c;best=v;}}}
for(float s=.5;s>.2;s*=.5){vec2 m=best;for(int i=0;i<9;i++){if(i==4)continue;vec2 v=m+vec2(i%3-1,i/3-1)*unit*s;float c=fit(v)+odd(v);if(c<least){least=c;best=v;}}}
o=vec4(best,least,1);}`;
// The moments in between. What's seen at a place at some moment can have come from several movements: its own, one beside it that passes over it, or
// none (a score that stands still). The one that finds the same thing in both pictures is it. `f` is where the first picture's bits go, `e` where the
// second one's came from. `from` and `to`: which part of the time between them. Four points of one plane (brightness, or one of the two colors) go into each pixel, so that what's read back is the plane itself.
const MELT = `${HEAD}uniform sampler2D c,d,e;uniform float wide,from,to,part;
float apart(vec2 x,vec2 y){if(gone(x)||gone(y))return .05;return abs(textureLod(a,x,1.).r-textureLod(b,y,1.).r)+.5*abs(textureLod(a,x,0.).r-textureLod(b,y,0.).r);}
float melt(vec2 u){vec2 way[3];way[0]=textureLod(f,u,0.).xy;way[1]=-textureLod(e,u,0.).xy;vec2 far=way[0];float reach=length(way[0]);if(length(way[1])>reach){far=way[1];reach=length(far);}
for(int r=1;r<=4;r++)for(int i=0;i<8;i++){float g=float(i)*.785398+float(r)*.39;vec2 h=u+vec2(cos(g),sin(g))*float(r*r)*6./size,v=i%2==0?textureLod(f,h,0.).xy:-textureLod(e,h,0.).xy;if(length(v)>reach){reach=length(v);far=v;}}
if(reach<.3)return textureLod(c,u,0.).r;
way[2]=far;
int n=int(clamp(reach*(to-from)*.5,4.,32.));float s=0.,still=.03+apart(u,u);
for(int i=0;i<n;i++){float t=clamp(mix(from,to,(float(i)+.5)/float(n)),0.,1.),least=still;vec2 v=vec2(0);
for(int k=0;k<6;k++){vec2 w=way[k/2],g=k%2==0?textureLod(f,u-w*t/size,0.).xy:-textureLod(e,u+w*(1.-t)/size,0.).xy;float m=min(.06,length(w-g)*.003)+apart(u-g*t/size,u+g*(1.-t)/size);if(m<least){least=m;v=g;}}
vec2 x=u-v*t/size,y=u+v*(1.-t)/size;float m=t;
if(least>.06){float i0=abs(textureLod(a,x,1.).r-textureLod(b,x,1.).r)+.01,i1=abs(textureLod(a,y,1.).r-textureLod(b,y,1.).r)+.01,q=t*i1/(t*i1+(1.-t)*i0);m=mix(t,q,smoothstep(.06,.14,least));}
if(gone(x))m=1.;else if(gone(y))m=0.;
s+=mix(textureLod(c,x,0.).r,textureLod(d,y,0.).r,m);}
return s/float(n);}
void main(){vec2 p=vec2((gl_FragCoord.x-.5)*4.+.5,gl_FragCoord.y);vec2 z=vec2(wide,wide*size.y/size.x);o=part*vec4(melt(p/z),melt((p+vec2(1,0))/z),melt((p+vec2(2,0))/z),melt((p+vec2(3,0))/z));}`;
const DONE = `${HEAD}void main(){o=texelFetch(a,ivec2(gl_FragCoord.xy),0);}`;
// From a small size to a big one: how far to look for a neighbor who knows better, how much neighbors count, and how big a bit is.
const jumps = (level, top) => level === top ? [0, 8, 4, 2, 1, 6, 3, 1, 1] : [[], [1], [2, 1], [4, 2, 1]][Math.min(level, 3)], calm = (level) => [0, 0.001, 0.0015, 0.0025, 0.003][Math.min(level, 4)], area = (level) => Math.min(level, 2);

// Pictures come in with the moment they were taken (`time`, in seconds), which needn't be even: a game draws when it can. What goes out is `rate`
// pictures a second, each with its shutter open for `open` of its time.
export function blurrer(w, h, rate, open, give) {
  const g = new OffscreenCanvas(4, 4).getContext("webgl2", { antialias: false, powerPreference: "high-performance" });
  if (!g || !g.getExtension("EXT_color_buffer_float")) throw new Error("Motion blur needs a graphics card that this computer doesn't have.");
  const program = (code) => {
    const p = g.createProgram();
    for (const [type, text] of [[g.VERTEX_SHADER, "#version 300 es\nvoid main(){gl_Position=vec4(gl_VertexID==1?3.:-1.,gl_VertexID==2?3.:-1.,0,1);}"], [g.FRAGMENT_SHADER, code]]) { const s = g.createShader(type); g.shaderSource(s, text); g.compileShader(s); g.attachShader(p, s); }
    g.linkProgram(p); if (!g.getProgramParameter(p, g.LINK_STATUS)) throw new Error("This graphics card can't make motion blur.");
    const at = {}; for (const n of ["a", "b", "c", "d", "e", "f", "size", "level", "reach", "area", "wide", "calm", "jump", "from", "to", "part"]) at[n] = g.getUniformLocation(p, n); return { p, at };
  };
  const texture = (iw, ih, kind, small) => { const t = g.createTexture(); g.bindTexture(g.TEXTURE_2D, t); g.texStorage2D(g.TEXTURE_2D, small ? Math.min(6, Math.floor(Math.log2(Math.max(iw, ih))) + 1) : 1, kind, iw, ih); for (const [n, v] of [[g.TEXTURE_MIN_FILTER, small ? g.LINEAR_MIPMAP_NEAREST : g.LINEAR], [g.TEXTURE_MAG_FILTER, g.LINEAR], [g.TEXTURE_WRAP_S, g.CLAMP_TO_EDGE], [g.TEXTURE_WRAP_T, g.CLAMP_TO_EDGE]]) g.texParameteri(g.TEXTURE_2D, n, v); return t; };
  const target = (iw, ih, kind) => { const t = texture(iw, ih, kind), b = g.createFramebuffer(); g.bindFramebuffer(g.FRAMEBUFFER, b); g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.TEXTURE_2D, t, 0); return { t, b, w: iw, h: ih }; };
  const small = program(SMALL), look = program(LOOK), melt = program(MELT), finish = program(DONE), planes = [[w, h], [w / 2, h / 2], [w / 2, h / 2]];
  const picture = () => { const t = texture(w / 2, h / 2, g.RGBA8, true), b = g.createFramebuffer(); g.bindFramebuffer(g.FRAMEBUFFER, b); g.framebufferTexture2D(g.FRAMEBUFFER, g.COLOR_ATTACHMENT0, g.TEXTURE_2D, t, 0); return Object.assign(planes.map(([iw, ih], i) => texture(iw, ih, g.R8, !i)), { small: { t, b, w: w / 2, h: h / 2 }, time: 0 }); };
  const top = Math.min(6, Math.max(2, Math.round(Math.log2(w / 60)))), levels = Array.from({ length: top }, (_, i) => top - i);
  const sized = [0, 1].map(() => levels.map((level) => [0, 1].map(() => ({ level, ...target(Math.ceil(w / 2 ** level), Math.ceil(h / 2 ** level), g.RGBA16F) }))));
  const sums = planes.map(([iw, ih]) => target(iw / 4, ih, g.RGBA16F)), outs = planes.map(([iw, ih]) => target(iw / 4, ih, g.RGBA8)); let now = picture(), next = picture(), began = null, made = 0;
  g.pixelStorei(g.UNPACK_ALIGNMENT, 1); g.pixelStorei(g.PACK_ALIGNMENT, 1); g.bindVertexArray(g.createVertexArray()); g.blendFunc(g.ONE, g.ONE);
  const put = (into, data) => { let at = 0; planes.forEach(([iw, ih], i) => { g.bindTexture(g.TEXTURE_2D, into[i]); g.texSubImage2D(g.TEXTURE_2D, 0, 0, 0, iw, ih, g.RED, g.UNSIGNED_BYTE, data.subarray(at, at + iw * ih)); if (!i) g.generateMipmap(g.TEXTURE_2D); at += iw * ih; }); };
  const run = ({ p, at }, to, given, whole = {}, more = {}, reach = null) => {
    g.useProgram(p); g.bindFramebuffer(g.FRAMEBUFFER, to.b); g.viewport(0, 0, to.w, to.h); g.uniform2f(at.size, w, h);
    Object.entries(given).forEach(([n, t], i) => { g.activeTexture(g.TEXTURE0 + i); g.bindTexture(g.TEXTURE_2D, t); g.uniform1i(at[n], i); }); g.activeTexture(g.TEXTURE0);
    for (const n in whole) g.uniform1i(at[n], whole[n]); for (const n in more) g.uniform1f(at[n], more[n]);
    if (reach) g.uniform2i(at.reach, ...reach);
    g.drawArrays(g.TRIANGLES, 0, 3);
  };
  const take = (into, data, time) => { put(into, data); into.time = time; run(small, into.small, { a: into[0], c: into[1], d: into[2] }); g.bindTexture(g.TEXTURE_2D, into.small.t); g.generateMipmap(g.TEXTURE_2D); };
  const moved = (a, b, sizes) => {                            // where everything in `a` is in `b`
    const far = Math.min(1, Math.abs(b.time - a.time) * 60) * w / 2 ** top, reach = [Math.ceil(far / 4), Math.ceil(far / 6)];      // up to a quarter of the picture in a sixtieth of a second
    let got = null;
    for (const [one, other] of sizes) for (const jump of jumps(one.level, top)) {
      const to = got === one ? other : one;
      run(look, to, { a: a.small.t, b: b.small.t, ...(got && { f: got.t }) }, { level: to.level, area: area(to.level) }, { calm: calm(to.level), jump }, got ? [0, 0] : reach); got = to;
    }
    return got.t;
  };
  return {
    add(data, time) {
      if (began === null) { began = time; take(now, data, 0); return; }
      take(next, data, time - began);
      // After a while without a new picture, nothing had moved until just before this one.
      const span = Math.min(next.time - now.time, 0.05), f = moved(now, next, sized[0]), e = moved(next, now, sized[1]);
      for (;; made++) {
        const begin = made / rate, long = open / rate, from = Math.max(begin, now.time), to = Math.min(begin + long, next.time);
        if (to > from) {
          g.enable(g.BLEND); sums.forEach((sum, i) => run(melt, sum, { a: now[0], b: next[0], c: now[i], d: next[i], f, e }, {}, { wide: planes[i][0], from: 1 - (next.time - from) / span, to: 1 - (next.time - to) / span, part: (to - from) / long })); g.disable(g.BLEND);
        }
        if (next.time < begin + long) break;
        const out = new Uint8Array(w * h * 3 / 2); let at = 0;
        outs.forEach((to, i) => { run(finish, to, { a: sums[i].t }); const size = planes[i][0] * planes[i][1]; g.readPixels(0, 0, to.w, to.h, g.RGBA, g.UNSIGNED_BYTE, out.subarray(at, at += size)); g.bindFramebuffer(g.FRAMEBUFFER, sums[i].b); g.clear(g.COLOR_BUFFER_BIT); });
        give(out);
      }
      [now, next] = [next, now]; if (g.isContextLost()) throw new Error("The graphics card stopped. Try again.");
    },
    end() { g.getExtension("WEBGL_lose_context")?.loseContext(); },
  };
}
