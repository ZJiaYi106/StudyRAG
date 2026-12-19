#version 300 es
precision highp float;

uniform vec2 uSize;
uniform vec2 uTilt;
uniform float uDark;
uniform float uSpread;
out vec4 pixel;

// Orthographic projection into the tilted plane of each page.
// Use the screen-space derivative of the rounded rectangle to give its
// bevel constant visual thickness, including at the four rounded corners.
mat2 rotation;
float incline;
float aa;
struct Face { vec2 local; vec2 normal; float edge; };
struct Sheet { Face face; float edge; float side; vec2 through; };

float box(vec2 p, vec2 size, float r) {
  vec2 q = abs(p) - size + r;
  return length(max(q, 0.)) + min(max(q.x, q.y), 0.) - r;
}

Face plane(vec2 p) {
  vec2 pt = rotation * vec2(p.x, p.y / incline);
  vec2 q = abs(pt) - vec2(1.13, .93) + .205;
  vec2 grad = max(q, 0.);
  if (max(q.x, q.y) <= 0.) grad = q.x > q.y ? vec2(1.,0.) : vec2(0.,1.);
  vec2 n = transpose(rotation) * (normalize(grad) * sign(pt + 1e-7));
  n.y /= incline;
  return Face(pt, normalize(n), box(pt, vec2(1.13,.93), .205) / max(length(n), 1e-5));
}

Sheet sheet(vec2 p, float lift) {
  vec2 v = p - vec2(.035 * uTilt.x * lift, lift);
  Face a = plane(v);
  Face b = plane(v - vec2(0.,.125));
  float d = min(a.edge, b.edge);
  // Join the two rounded profiles along their vertical common tangent.
  vec2 corner = transpose(rotation) * vec2(1.13-.205, -.93+.205);
  float sideY = v.y - sign(v.x) * corner.y * incline;
  if (sideY >= 0. && sideY <= .125) d = min(d, abs(v.x) - corner.x - .205);
  float wall = smoothstep(-.014, .016, a.edge);
  vec2 n = a.normal;
  // Both the bevel and the vertical edge refract the pages underneath.
  float bend = .16 * exp(-abs(a.edge)*15.) + wall*.045;
  vec2 by = p - n * bend + vec2(.012 * uTilt.x, -.041) - .028*v;
  return Sheet(a, d, wall, mix(p, by, 1.-smoothstep(-aa,aa,d)));
}

float bell(float x) { return exp(-x*x); }
float stroke(float d, float w) { return 1.-smoothstep(w-aa*.65, w+aa*.65, abs(d)); }

vec3 desk(vec2 p) {
  vec3 base = mix(vec3(.979,.982,.99), vec3(.066,.072,.087), uDark);
  vec2 grid = abs(fract(p / .293 + .5)-.5) * .293;
  float lines = stroke(min(grid.x, grid.y), .0035);
  float falloff = 1.-smoothstep(.9,2.08,length(p*vec2(.92,1.15)));
  base += mix(-.088,.13,uDark) * lines * falloff;
  base += vec3(-.045,-.02,.016) * bell(length(p-vec2(.36,.2))*.81);
  vec2 shadow = (p - vec2(.01,.85)) / vec2(.92,.302);
  base *= 1.-.25*exp(-dot(shadow,shadow));
  base += vec3(.06,.12,.24) * bell(length(shadow-vec2(.45,-.26))*1.6) * (.3 + uDark);
  return base;
}

vec3 printLines(vec2 p, vec3 base) {
  // Text engraved on the upper glass page. The third line is a search hit.
  vec2 q = p + vec2(.70,.44);
  for(int i=0; i<5; i++){
    float w = i==0 ? .36 : i==4 ? .47 : i==2 ? .60 : .70;
    float d = box(q - vec2(w, float(i)*.213), vec2(w, i==0 ? .066 : .041), .041);
    vec3 ink = mix(vec3(.16,.23,.35), vec3(.88,.93,1.), uDark);
    if(i==2) ink = vec3(.05,.36,1.);
    base += .39 * stroke(d-.008,.004);
    base = mix(base, ink, (i==0 || i==2 ? .91:.52)*(1.-smoothstep(-aa,aa,d*.62)));
  }
  return base;
}

vec3 paint(Sheet s, vec3 behind, float layer) {
  float d = s.edge;
  vec2 n = s.face.normal;
  vec2 p = s.face.local;
  float depth = max(0., -s.face.edge);
  float edge = exp(-abs(d)*23.);
  float inner = exp(-depth*19.);
  float t = clamp(s.face.edge/.125/max(n.y,.06),0.,1.);
  vec3 light = vec3(.86,.94,1.);
  vec3 ink = mix(vec3(.085,.15,.28),vec3(.04,.06,.09), uDark);
  float glaze = dot(n,normalize(vec2(-.54 + uTilt.x*.36, -.87)));
  float glint = pow(abs(glaze),8.);
  float band = p.x - .52*p.y + uTilt.x*.40 - uTilt.y*.23;

  // Reflected strips of soft studio light. The middle sheet is blue glass.
  vec3 tint = mix(vec3(.76,.865,.999), vec3(.225,.37,.60),uDark);
  float highlight = .28*bell((band+.56)*2.8) + .16*bell((band+.74)*12.) + .16*bell((band-.91)*7.);
  vec3 face = mix(behind,tint,.31+.15*uDark) + highlight*.7;
  face = mix(face,light,.15*inner);
  if(layer==1.) {
    face = mix(face, mix(vec3(.035,.29,.98),vec3(.25,.75,1.),smoothstep(-.9,1.,band)),.84);
    face += highlight*vec3(.65,.86,.89);
  }
  if(layer==2.) {
    face = mix(face, mix(vec3(.902,.953,1.),vec3(.24,.35,.55),uDark),.42);
    face = printLines(p,face);
  }
  // Bevel, polished inner lip, and the secondary reflection in the side wall.
  float v = .5 + .5 * sin(10.*t + 2.*n.x + uTilt.x*1.6);
  vec3 wall = mix(ink,light,.28+.53*v+.14*glaze);
  if(layer==1.) wall *= vec3(.26,.60,1.22);
  wall = mix(wall,behind,.20);
  wall += .22*bell((t-.82)*17.) + .42*glint;
  vec3 body = mix(face,wall,s.side);
  body -= inner*(1.-s.side)*vec3(.16,.13,.08);
  body += light*(.22+.46*glint)*bell((depth-.038)*70.)*(1.-s.side);
  body = mix(body,ink,edge*.45);
  body += (.65+.4*glint)*stroke(s.face.edge+.010,.007);
  body += (.60+.6*glint)*stroke(d+.009,.005);
  body += (.24+.66*glint)*bell((d+.026)*110.);
  body += (vec3(.24,.56,1.) * .23) * stroke(d+.043,.005);
  float outside = smoothstep(-aa,aa,d);
  return mix(body,behind*(1.-.17*exp(-max(0.,d)*18.)),outside);
}

void main(){
  vec2 p = (gl_FragCoord.xy - uSize*.5) * vec2(1.,-1.) * (3.04/uSize.y);
  aa = 2.65/uSize.y;
  float a = .61 + uTilt.x*.125;
  rotation = mat2(cos(a),-sin(a),sin(a),cos(a));
  incline = .535 + uTilt.y*.074;
  float gap = .405 + uSpread*.112;
  Sheet top = sheet(p,-gap-.115);
  Sheet mid = sheet(top.through,-.115);
  Sheet low = sheet(mid.through,gap-.115);
  vec3 color = desk(low.through);
  color = paint(low,color,0.);
  color = paint(mid,color,1.);
  color = paint(top,color,2.);
  pixel = vec4(color,1.);
}
