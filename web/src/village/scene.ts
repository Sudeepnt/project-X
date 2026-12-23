/** The village in 3D: houses, streets, the square, and roads between businesses. No React in here. */
import {
  AmbientLight,
  BoxGeometry,
  type BufferGeometry,
  CircleGeometry,
  Color,
  ConeGeometry,
  CylinderGeometry,
  DirectionalLight,
  DynamicDrawUsage,
  ExtrudeGeometry,
  Fog,
  Group,
  HemisphereLight,
  IcosahedronGeometry,
  InstancedMesh,
  Matrix4,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  NeutralToneMapping,
  type Object3D,
  PCFSoftShadowMap,
  PerspectiveCamera,
  QuadraticBezierCurve3,
  Quaternion,
  Raycaster,
  RingGeometry,
  Scene,
  Shape,
  SphereGeometry,
  SRGBColorSpace,
  TorusGeometry,
  TubeGeometry,
  Vector2,
  Vector3,
  WebGLRenderer,
} from "three";
import { MapControls } from "three/examples/jsm/controls/MapControls.js";
import { extent, hash, plotAt, SQUARE, streetRadius } from "./layout";

export type Tone = "accent" | "good" | "warning" | "critical" | "quiet";

export interface House {
  id: string;
  plot: number;
  /** Decides the roof colour: the same trade has the same roof. */
  trade: string;
  /** 1 to 3 storeys: how much this business has done here. */
  storeys: number;
  /** Lights on: open for business right now. */
  lit: boolean;
  you?: boolean;
  /** Stands back while others are being looked at. */
  dim?: boolean;
  /** A lantern over the roof and a ring around the plot. */
  signal?: Tone;
}

export interface Road {
  id: string;
  from: string;
  to: string;
  tone: Tone;
  /** Something is travelling along it: the two sides are talking. */
  busy: boolean;
}

export interface Landmark {
  id: string;
  kind: "hall" | "tower" | "office";
}

interface Look {
  sky: string;
  grass: string;
  edge: string;
  road: string;
  water: string;
  sun: string;
  sunPower: number;
  sky2: string;
  ground: string;
  hemi: number;
  ambient: number;
  leaf: string[];
  dark: string;
  light: string;
}

const DAY: Look = {
  sky: "#cfe8f1",
  grass: "#a8cc7e",
  edge: "#c9b48c",
  road: "#f0e3c6",
  water: "#8fcbdc",
  sun: "#fff1da",
  sunPower: 2.3,
  sky2: "#eaf4f7",
  ground: "#8fa56f",
  hemi: 1.5,
  ambient: 0.45,
  leaf: ["#5f9e4f", "#7fb257", "#4c8c55"],
  dark: "#5f7480",
  light: "#ffe7a8",
};
const NIGHT: Look = {
  sky: "#141d2b",
  grass: "#3f6350",
  edge: "#5a564c",
  road: "#8b887f",
  water: "#213a50",
  sun: "#e3e8fa",
  sunPower: 1.15,
  sky2: "#93a5bd",
  ground: "#2a3f36",
  hemi: 1.25,
  ambient: 0.35,
  leaf: ["#3e6b50", "#4a7a55", "#386049"],
  dark: "#222c3d",
  light: "#ffd27a",
};

const ROOFS = ["#c4694a", "#4f6d8f", "#7a8f4f", "#8a5a78", "#c7963f", "#3f8580", "#a34e4e", "#66628f"];
const WALLS = ["#f6efe1", "#f3e4cf", "#e9ece8", "#f4dccb", "#e6e3f0", "#f7f3ea"];
const TONES: Record<Tone, string> = {
  accent: "#1c7be0",
  good: "#28a765",
  warning: "#eb9a22",
  critical: "#db4a3f",
  quiet: "#8b94a0",
};

const W = 5.4;
const D = 4.5;
const STOREY = 2.5;
const ROOF = 2.5;
const UP = new Vector3(0, 1, 0);

/** A gable roof one unit wide, high and deep, so it can be stretched to any house. */
function gable(): BufferGeometry {
  const s = new Shape();
  s.moveTo(-0.5, 0);
  s.lineTo(0.5, 0);
  s.lineTo(0, 1);
  s.closePath();
  const g = new ExtrudeGeometry(s, { depth: 1, bevelEnabled: false });
  g.translate(0, 0, -0.5);
  return g;
}

/** A plain instanced part: every house's walls are one draw call, every roof another. */
class Part {
  readonly mesh: InstancedMesh;
  private n = 0;
  constructor(
    geometry: BufferGeometry,
    material: MeshStandardMaterial | MeshBasicMaterial,
    max: number,
    shadow = true,
  ) {
    this.mesh = new InstancedMesh(geometry, material, Math.max(max, 1));
    this.mesh.castShadow = shadow;
    this.mesh.receiveShadow = shadow;
    this.mesh.frustumCulled = false;
    this.mesh.instanceMatrix.setUsage(DynamicDrawUsage);
    this.mesh.count = 0;
  }
  add(matrix: Matrix4, color: Color): number {
    const i = this.n++;
    this.mesh.setMatrixAt(i, matrix);
    this.mesh.setColorAt(i, color);
    this.mesh.count = this.n;
    return i;
  }
  done(): void {
    this.mesh.instanceMatrix.needsUpdate = true;
    if (this.mesh.instanceColor) this.mesh.instanceColor.needsUpdate = true;
    this.mesh.computeBoundingSphere();
  }
}

export interface Pin {
  x: number;
  y: number;
  distance: number;
  visible: boolean;
}

export interface VillageOptions {
  onPick: (id: string | null) => void;
  onHover: (id: string | null) => void;
  /** Called after every frame drawn, so labels can follow. */
  onFrame: () => void;
  still: boolean;
}

export class VillageScene {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(32, 1, 1, 4000);
  private readonly controls: MapControls;
  private readonly world = new Group();
  private readonly signals = new Group();
  private readonly roads = new Group();
  private readonly sun = new DirectionalLight();
  private readonly hemi = new HemisphereLight();
  private readonly ambient = new AmbientLight();
  private readonly ray = new Raycaster();
  private readonly anchors = new Map<string, Vector3>();
  private walls: Part | null = null;
  private roofs: Part | null = null;
  private picks: string[] = [];
  private marks: { id: string; object: Object3D }[] = [];
  private travellers: { mesh: Mesh; curve: QuadraticBezierCurve3; at: number; speed: number }[] = [];
  private lanterns: Mesh[] = [];
  private houses: House[] = [];
  private landmarks: Landmark[] = [];
  private roadList: Road[] = [];
  private look: Look = DAY;
  private radius = 60;
  private flight: { from: Vector3; to: Vector3; eye: Vector3; eyeTo: Vector3; at: number } | null = null;
  private frame = 0;
  private dirty = true;
  private last = 0;
  private hovered: string | null = null;
  private width = 1;
  private height = 1;
  private inset = { left: 0, right: 0, bottom: 0 };
  private readonly cleanups: (() => void)[] = [];

  constructor(
    private readonly canvas: HTMLCanvasElement,
    private readonly options: VillageOptions,
  ) {
    this.renderer = new WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
    this.renderer.outputColorSpace = SRGBColorSpace;
    this.renderer.toneMapping = NeutralToneMapping;
    this.renderer.toneMappingExposure = 1;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = PCFSoftShadowMap;
    this.renderer.shadowMap.autoUpdate = false;
    this.scene.add(this.world, this.signals, this.roads, this.sun, this.sun.target, this.hemi, this.ambient);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    this.sun.shadow.bias = -0.0006;
    this.sun.shadow.normalBias = 0.05;

    this.camera.position.set(0, 62, 78);
    this.controls = new MapControls(this.camera, canvas);
    this.controls.enableDamping = !options.still;
    this.controls.dampingFactor = 0.09;
    this.controls.minDistance = 22;
    this.controls.maxDistance = 190;
    this.controls.minPolarAngle = 0.35;
    this.controls.maxPolarAngle = 1.18;
    this.controls.zoomToCursor = true;
    const moved = () => {
      this.keepNear();
      this.dirty = true;
    };
    this.controls.addEventListener("change", moved);
    this.controls.addEventListener("start", () => {
      this.flight = null;
    });
    this.listen();
    this.frame = requestAnimationFrame(this.tick);
  }

  private listen(): void {
    const at = new Vector2();
    let down: [number, number] | null = null;
    const find = (e: PointerEvent): string | null => {
      const box = this.canvas.getBoundingClientRect();
      at.set(((e.clientX - box.left) / box.width) * 2 - 1, -((e.clientY - box.top) / box.height) * 2 + 1);
      return this.pick(at);
    };
    const onDown = (e: PointerEvent) => {
      down = [e.clientX, e.clientY];
    };
    const onUp = (e: PointerEvent) => {
      // A drag moves the map; only a real click opens a house.
      if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) this.options.onPick(find(e));
      down = null;
    };
    const onMove = (e: PointerEvent) => {
      if (down || e.pointerType === "touch") return;
      this.hover(find(e));
    };
    const onLeave = () => this.hover(null);
    this.canvas.addEventListener("pointerdown", onDown);
    this.canvas.addEventListener("pointerup", onUp);
    this.canvas.addEventListener("pointermove", onMove);
    this.canvas.addEventListener("pointerleave", onLeave);
    this.cleanups.push(() => {
      this.canvas.removeEventListener("pointerdown", onDown);
      this.canvas.removeEventListener("pointerup", onUp);
      this.canvas.removeEventListener("pointermove", onMove);
      this.canvas.removeEventListener("pointerleave", onLeave);
    });
  }

  private hover(id: string | null): void {
    if (id === this.hovered) return;
    this.hovered = id;
    this.canvas.style.cursor = id ? "pointer" : "";
    this.options.onHover(id);
    this.dirty = true;
  }

  private pick(at: Vector2): string | null {
    this.ray.setFromCamera(at, this.camera);
    const parts = [this.walls?.mesh, this.roofs?.mesh].filter((m): m is InstancedMesh => !!m);
    const hits = this.ray.intersectObjects([...parts, ...this.marks.map((m) => m.object)], true);
    for (const hit of hits) {
      if (hit.instanceId !== undefined && parts.includes(hit.object as InstancedMesh))
        return this.picks[hit.instanceId] ?? null;
      for (let o: Object3D | null = hit.object; o; o = o.parent) {
        const mark = this.marks.find((m) => m.object === o);
        if (mark) return mark.id;
      }
    }
    return null;
  }

  private keepNear(): void {
    const t = this.controls.target;
    const away = Math.hypot(t.x, t.z);
    if (away > this.radius) {
      const k = this.radius / away;
      this.camera.position.x += t.x * (k - 1);
      this.camera.position.z += t.z * (k - 1);
      t.x *= k;
      t.z *= k;
    }
    t.y = 0;
  }

  /* ---------------------------------------------------------------- what stands in the village */

  set(houses: House[], landmarks: Landmark[], night: boolean): void {
    this.houses = houses;
    this.landmarks = landmarks;
    this.look = night ? NIGHT : DAY;
    this.build();
    this.setRoads(this.roadList);
  }

  private standard(color: string): MeshStandardMaterial {
    return new MeshStandardMaterial({ color, roughness: 0.92, metalness: 0 });
  }

  private clear(group: Group): void {
    group.traverse((o) => {
      const mesh = o as Mesh;
      if (mesh.geometry) mesh.geometry.dispose();
      const material = mesh.material;
      if (Array.isArray(material)) for (const m of material) m.dispose();
      else if (material) material.dispose();
      if (o instanceof InstancedMesh) o.dispose();
    });
    group.clear();
  }

  private flat(geometry: BufferGeometry, color: string, y: number): Mesh {
    geometry.rotateX(-Math.PI / 2);
    const mesh = new Mesh(geometry, this.standard(color));
    mesh.position.y = y;
    mesh.receiveShadow = true;
    this.world.add(mesh);
    return mesh;
  }

  private build(): void {
    const look = this.look;
    this.clear(this.world);
    this.clear(this.signals);
    this.anchors.clear();
    this.marks = [];
    this.lanterns = [];
    const { rings, radius } = extent(this.houses.map((h) => h.plot));
    this.radius = radius;

    this.scene.background = new Color(look.sky);
    this.scene.fog = new Fog(look.sky, radius * 7 + 60, radius * 11 + 260);
    this.sun.color.set(look.sun);
    this.sun.intensity = look.sunPower;
    this.sun.position.set(radius * 0.75, radius * 1.15 + 20, radius * 0.45);
    const c = this.sun.shadow.camera;
    c.left = c.bottom = -radius - 6;
    c.right = c.top = radius + 6;
    c.near = 1;
    c.far = radius * 4 + 60;
    c.updateProjectionMatrix();
    this.hemi.color.set(look.sky2);
    this.hemi.groundColor.set(look.ground);
    this.hemi.intensity = look.hemi;
    this.ambient.intensity = look.ambient;
    this.controls.maxDistance = radius * 6.5;

    // The green stands in water, so the edge of the village is a shore and not a cut.
    this.flat(new CircleGeometry(radius * 5 + 200, 48), look.water, -1.9);
    const bank = new Mesh(new CylinderGeometry(radius, radius + 3.5, 1.9, 96), this.standard(look.edge));
    bank.position.y = -1.0;
    this.world.add(bank);
    this.flat(new CircleGeometry(radius - 0.2, 96), look.grass, 0);
    this.flat(new CircleGeometry(SQUARE, 64), look.road, 0.05);
    for (let r = 0; r < rings; r++) {
      const at = streetRadius(r);
      this.flat(new RingGeometry(at - 1.9, at + 1.9, 128), look.road, 0.04);
    }
    const length = streetRadius(rings - 1) - SQUARE + 2;
    for (let q = 0; q < 4; q++) {
      const lane = new BoxGeometry(3, 0.02, length);
      lane.translate(0, 0.03, SQUARE - 1 + length / 2);
      const mesh = new Mesh(lane, this.standard(look.road));
      mesh.rotation.y = (q * Math.PI) / 2;
      mesh.receiveShadow = true;
      this.world.add(mesh);
    }
    this.buildHouses();
    this.buildTrees(rings);
    this.buildLamps(rings);
    this.buildSquare();
    this.renderer.shadowMap.needsUpdate = true;
    this.dirty = true;
  }

  private buildHouses(): void {
    const look = this.look;
    const n = this.houses.length;
    const matte = () => new MeshStandardMaterial({ roughness: 0.95, metalness: 0 });
    const box = new BoxGeometry(1, 1, 1);
    const walls = new Part(box, matte(), n);
    const roofs = new Part(gable(), matte(), n);
    const trim = new Part(new BoxGeometry(1, 1, 1), matte(), n * 5);
    const bushes = new Part(new IcosahedronGeometry(0.5, 1), matte(), n * 4);
    // Windows and doors give their own colour, whatever the light: that is what "lights on" looks like.
    const panes = new Part(new BoxGeometry(1, 1, 1), new MeshBasicMaterial({ toneMapped: false }), n * 24, false);
    const m = new Matrix4();
    const base = new Matrix4();
    const q = new Quaternion();
    const one = new Vector3(1, 1, 1);
    const color = new Color();
    const back = new Color(look.grass);
    const put = (part: Part, x: number, y: number, z: number, sx: number, sy: number, sz: number, paint: Color) => {
      m.compose(new Vector3(x, y, z), new Quaternion(), new Vector3(sx, sy, sz)).premultiply(base);
      return part.add(m, paint);
    };
    this.picks = [];
    for (const h of this.houses) {
      const p = plotAt(h.plot);
      const storeys = Math.min(3, Math.max(1, Math.round(h.storeys)));
      const wide = W + hash(h.id, 3) * 0.9;
      const high = storeys * STOREY + 0.5;
      base.compose(new Vector3(p.x, 0, p.z), q.setFromAxisAngle(UP, p.turn), one);
      const paint = (hex: string) => {
        color.set(hex);
        return h.dim ? color.lerp(back, 0.62) : color;
      };
      const wall = WALLS[Math.floor(hash(h.id, 1) * WALLS.length)] as string;
      const roof = ROOFS[Math.floor(hash(h.trade || h.id, 2) * ROOFS.length)] as string;
      put(walls, 0, high / 2, 0, wide, high, D, paint(wall));
      this.picks.push(h.id);
      put(roofs, 0, high, 0, wide + 0.9, ROOF, D + 0.9, paint(roof));
      put(trim, wide * 0.27, high + ROOF * 0.72, -0.7, 0.55, 1.3, 0.55, paint("#b9a48c"));
      put(trim, 0, 0.12, D / 2 + 0.55, 1.7, 0.24, 1.1, paint("#cbbfa9"));
      put(trim, 0, 2.25, D / 2 + 0.38, 1.95, 0.16, 0.9, paint(roof));
      put(panes, 0, 1.08, D / 2 + 0.03, 1.15, 1.9, 0.1, paint(this.shade(roof, 0.62)));
      const glass = h.lit ? look.light : look.dark;
      for (let s = 0; s < storeys; s++) {
        const y = 1.5 + s * STOREY;
        for (const x of s === 0 ? [-1.75, 1.75] : [-1.75, 0, 1.75])
          put(panes, x * (wide / W), y, D / 2 + 0.03, 0.88, 1.1, 0.08, paint(glass));
        for (const side of [-1, 1]) put(panes, (side * wide) / 2, y, 0, 0.08, 1.1, 1.05, paint(glass));
      }
      for (const [bx, bz, s] of [
        [-wide / 2 + 0.5, D / 2 + 0.55, 1.15],
        [wide / 2 - 0.5, D / 2 + 0.55, 0.95],
        [wide / 2 - 1.5, D / 2 + 0.6, 0.75],
      ] as const)
        put(bushes, bx, 0.3, bz, s, s * 0.95, s, paint(look.leaf[Math.floor(hash(h.id, bx * 9) * 3)] as string));
      this.anchors.set(h.id, new Vector3(p.x, high + ROOF + 1.1, p.z));
      if (h.you) this.flag(p.x, high + ROOF, p.z);
      if (h.signal) this.signal(p.x, high + ROOF + 1.5, p.z, h.signal);
    }
    for (const part of [walls, roofs, trim, bushes, panes]) {
      part.done();
      this.world.add(part.mesh);
    }
    this.walls = walls;
    this.roofs = roofs;
  }

  private shade(hex: string, k: number): string {
    return `#${new Color(hex).multiplyScalar(k).getHexString()}`;
  }

  private flag(x: number, y: number, z: number): void {
    const pole = new Mesh(new CylinderGeometry(0.07, 0.07, 3.4, 8), this.standard("#f4f1ea"));
    pole.position.set(x, y + 1, z);
    const cloth = new Mesh(new BoxGeometry(1.7, 0.95, 0.06), new MeshBasicMaterial({ color: TONES.accent }));
    cloth.position.set(x + 0.9, y + 2.15, z);
    pole.castShadow = cloth.castShadow = true;
    const ring = new Mesh(new RingGeometry(4.6, 5, 48), new MeshBasicMaterial({ color: TONES.accent }));
    ring.rotation.x = -Math.PI / 2;
    ring.position.set(x, 0.09, z);
    this.world.add(pole, cloth, ring);
  }

  private signal(x: number, y: number, z: number, tone: Tone): void {
    const paint = TONES[tone];
    const lantern = new Mesh(
      new SphereGeometry(0.62, 20, 14),
      new MeshBasicMaterial({ color: paint, toneMapped: false }),
    );
    lantern.position.set(x, y, z);
    lantern.userData.y = y;
    const ring = new Mesh(
      new RingGeometry(4.5, 5, 48),
      new MeshBasicMaterial({ color: paint, transparent: true, opacity: 0.85 }),
    );
    ring.rotation.x = -Math.PI / 2;
    ring.position.set(x, 0.08, z);
    this.lanterns.push(lantern);
    this.signals.add(lantern, ring);
  }

  private buildTrees(rings: number): void {
    const look = this.look;
    const spots: [number, number, number][] = [];
    const taken = this.houses.map((h) => plotAt(h.plot));
    const free = (x: number, z: number) => taken.every((p) => (p.x - x) ** 2 + (p.z - z) ** 2 > 36);
    const total = 60 + rings * 90;
    for (let i = 0; i < total; i++) {
      const a = hash(`t${i}`, 5) * Math.PI * 2;
      const r = SQUARE + 4 + Math.sqrt(hash(`t${i}`, 6)) * (this.radius - SQUARE - 6);
      const x = Math.cos(a) * r;
      const z = Math.sin(a) * r;
      const street = Array.from({ length: rings }, (_, k) => Math.abs(r - streetRadius(k))).some((d) => d < 3.4);
      if (street || Math.abs(x) < 3.4 || Math.abs(z) < 3.4 || !free(x, z)) continue;
      if (spots.some(([sx, sz]) => (sx - x) ** 2 + (sz - z) ** 2 < 7)) continue;
      spots.push([x, z, 0.75 + hash(`t${i}`, 7) * 0.7]);
    }
    const trunk = new Part(new CylinderGeometry(0.2, 0.28, 1.4, 7), this.standard("#ffffff"), spots.length);
    const round = new Part(new IcosahedronGeometry(1.35, 1), this.standard("#ffffff"), spots.length);
    const tall = new Part(new ConeGeometry(1.25, 3.6, 9), this.standard("#ffffff"), spots.length);
    const m = new Matrix4();
    const color = new Color();
    spots.forEach(([x, z, s], i) => {
      const scale = new Vector3(s, s, s);
      const q = new Quaternion().setFromAxisAngle(UP, i);
      trunk.add(m.compose(new Vector3(x, 0.7 * s, z), q, scale), color.set("#8a7258"));
      const pine = hash(`t${i}`, 8) < 0.35;
      color.set(look.leaf[i % look.leaf.length] as string);
      (pine ? tall : round).add(m.compose(new Vector3(x, (pine ? 2.9 : 2.2) * s, z), q, scale), color);
    });
    for (const part of [trunk, round, tall]) {
      part.done();
      this.world.add(part.mesh);
    }
  }

  /** Lamps along the streets and lanes: lit at night, posts by day. */
  private buildLamps(rings: number): void {
    const spots: [number, number][] = [];
    for (let r = 0; r < rings; r++) {
      const radius = streetRadius(r) + 2.6;
      const n = 8 + r * 8;
      for (let i = 0; i < n; i++) {
        const a = ((i + 0.5) / n) * Math.PI * 2;
        const x = Math.cos(a) * radius;
        const z = Math.sin(a) * radius;
        if (Math.abs(x) > 3 && Math.abs(z) > 3) spots.push([x, z]);
      }
    }
    for (const [x, z] of [
      [8.6, 8.6],
      [-8.6, 8.6],
      [8.6, -8.6],
      [-8.6, -8.6],
    ] as const)
      spots.push([x, z]);
    const post = new Part(new CylinderGeometry(0.07, 0.1, 2.6, 6), this.standard("#ffffff"), spots.length);
    const glass = new MeshBasicMaterial({ toneMapped: false });
    const lamp = new Part(new SphereGeometry(0.27, 12, 8), glass, spots.length, false);
    const m = new Matrix4();
    const color = new Color();
    for (const [x, z] of spots) {
      post.add(m.makeTranslation(x, 1.3, z), color.set("#4a4f57"));
      lamp.add(m.makeTranslation(x, 2.75, z), color.set(this.look === NIGHT ? "#ffdf9c" : "#f7f3e6"));
    }
    for (const part of [post, lamp]) {
      part.done();
      this.world.add(part.mesh);
    }
  }

  private buildSquare(): void {
    const look = this.look;
    const stone = "#d9d2c4";
    const fountain = new Group();
    const add = (g: BufferGeometry, color: string, y: number, basic = false) => {
      const mesh = new Mesh(g, basic ? new MeshBasicMaterial({ color }) : this.standard(color));
      mesh.position.y = y;
      mesh.castShadow = mesh.receiveShadow = !basic;
      fountain.add(mesh);
    };
    add(new CylinderGeometry(2.5, 2.7, 0.7, 40), stone, 0.35);
    add(new CylinderGeometry(2.15, 2.15, 0.1, 40), look === DAY ? "#7fbccb" : "#2d5a7a", 0.72, true);
    add(new CylinderGeometry(0.3, 0.45, 1.9, 16), stone, 1.4);
    add(new CylinderGeometry(1.05, 0.4, 0.4, 24), stone, 2.4);
    add(new TorusGeometry(2.45, 0.16, 8, 48).rotateX(Math.PI / 2), stone, 0.72);
    this.world.add(fountain);

    const places: [number, number][] =
      this.landmarks.length === 1
        ? [[0, -7.2]]
        : [
            [-7.2, -4.2],
            [7.2, -4.2],
            [0, 7.4],
          ];
    this.landmarks.slice(0, 3).forEach((mark, i) => {
      const [x, z] = places[i] as [number, number];
      const g = new Group();
      const part = (geometry: BufferGeometry, color: string, px: number, py: number, pz: number, glow = false) => {
        const mesh = new Mesh(
          geometry,
          glow ? new MeshBasicMaterial({ color, toneMapped: false }) : this.standard(color),
        );
        mesh.position.set(px, py, pz);
        mesh.castShadow = mesh.receiveShadow = !glow;
        g.add(mesh);
      };
      let top = 6;
      if (mark.kind === "tower") {
        part(new CylinderGeometry(1.5, 1.9, 6.6, 20), "#e8e1f1", 0, 3.3, 0);
        part(new CylinderGeometry(2, 2, 0.3, 24), "#66628f", 0, 6.7, 0);
        part(new SphereGeometry(1.75, 24, 12, 0, Math.PI * 2, 0, Math.PI / 2), "#66628f", 0, 6.8, 0);
        for (const a of [0, 2.1, 4.2])
          part(new BoxGeometry(0.6, 0.9, 0.6), look.light, Math.sin(a) * 1.45, 4.4, Math.cos(a) * 1.45, true);
        part(new BoxGeometry(0.9, 1.6, 0.3), "#4a4670", 0, 0.8, 1.75);
        top = 9.6;
      } else {
        const office = mark.kind === "office";
        const w = office ? 8.4 : 5.6;
        const h = office ? 5.4 : 3.4;
        part(new BoxGeometry(w, h, 4.4), "#f4ede0", 0, h / 2, 0);
        const roof = gable();
        roof.scale(w + 1, 2.3, 5.4);
        part(roof, office ? "#1c5a9e" : "#28765f", 0, h, 0);
        part(new BoxGeometry(1.3, 2, 0.12), office ? "#123c69" : "#1b5040", 0, 1, 2.23);
        for (const px of office ? [-3, -1.7, 1.7, 3] : [-1.8, 1.8])
          for (const py of office ? [1.5, 3.9] : [1.7])
            part(new BoxGeometry(0.85, 1.1, 0.1), look.light, px, py, 2.23, true);
        part(new CylinderGeometry(0.42, 0.42, 1.2, 12), "#f4ede0", 0, h + 2.7, 0);
        part(new ConeGeometry(0.7, 1, 12), office ? "#1c5a9e" : "#28765f", 0, h + 3.8, 0);
        top = h + 5.4;
      }
      g.position.set(x, 0, z);
      this.world.add(g);
      this.marks.push({ id: mark.id, object: g });
      this.anchors.set(mark.id, new Vector3(x, top, z));
    });
  }

  /* ---------------------------------------------------------------- roads between businesses */

  setRoads(roads: Road[]): void {
    this.roadList = roads;
    this.clear(this.roads);
    this.travellers = [];
    roads.forEach((road, i) => {
      const a = this.anchors.get(road.from);
      const b = this.anchors.get(road.to);
      if (!a || !b) return;
      const from = a.clone().setY(a.y - 1.2);
      const to = b.clone().setY(b.y - 1.2);
      const far = from.distanceTo(to);
      const middle = from.clone().lerp(to, 0.5);
      middle.y = Math.max(from.y, to.y) + 3 + far * 0.24;
      const curve = new QuadraticBezierCurve3(from, middle, to);
      const paint = TONES[road.tone];
      this.roads.add(
        new Mesh(
          new TubeGeometry(curve, 44, 0.13, 6),
          new MeshBasicMaterial({ color: paint, transparent: true, opacity: road.busy ? 0.9 : 0.55 }),
        ),
      );
      if (road.busy) {
        const letter = new Mesh(
          new BoxGeometry(1, 0.68, 0.2),
          new MeshBasicMaterial({ color: "#ffffff", toneMapped: false }),
        );
        const stamp = new Mesh(new BoxGeometry(0.34, 0.34, 0.24), new MeshBasicMaterial({ color: paint }));
        letter.add(stamp);
        this.roads.add(letter);
        this.travellers.push({ mesh: letter, curve, at: this.options.still ? 0.5 : i * 0.31, speed: 6 / (far + 10) });
      }
    });
    this.place(0);
    this.dirty = true;
  }

  private place(dt: number): void {
    for (const t of this.travellers) {
      t.at = (t.at + dt * t.speed) % 2;
      const k = t.at < 1 ? t.at : 2 - t.at; // there and back: it's a conversation
      t.curve.getPoint(k * k * (3 - 2 * k), t.mesh.position);
      t.mesh.quaternion.copy(this.camera.quaternion);
    }
  }

  /* ---------------------------------------------------------------- camera */

  /** The point a panel leaves free: the view is shifted so what you look at isn't behind it. */
  resize(width: number, height: number, inset = { left: 0, right: 0, bottom: 0 }): void {
    if (width < 2 || height < 2) return;
    this.width = width;
    this.height = height;
    this.inset = inset;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(width, height, false);
    this.camera.aspect = width / height;
    this.camera.setViewOffset(
      width,
      height,
      Math.round((inset.right - inset.left) / 2),
      Math.round(inset.bottom / 2),
      width,
      height,
    );
    this.camera.updateProjectionMatrix();
    this.dirty = true;
  }

  /** Look at a house from its street, or at the whole village. */
  goTo(id: string | null, jump = false): void {
    const anchor = id ? this.anchors.get(id) : undefined;
    const to = anchor ? new Vector3(anchor.x, 0, anchor.z) : new Vector3(0, 0, 0);
    const { left, right, bottom } = this.inset;
    const half = Math.tan((this.camera.fov * Math.PI) / 360);
    const wide = (half * Math.max(this.width - left - right, 120)) / this.height;
    const tall = (half * Math.max(this.height - bottom, 120)) / this.height;
    // Far enough for the whole green, seen at a slant, to fit in the part no panel covers.
    const whole = Math.max((this.radius * 0.9) / wide, (this.radius * 0.72) / tall);
    const reach = anchor ? 56 : Math.min(whole, this.controls.maxDistance);
    const eye = new Vector3(0.28, 0.72, 0.78).normalize().multiplyScalar(reach).add(to);
    if (jump || this.options.still) {
      this.controls.target.copy(to);
      this.camera.position.copy(eye);
      this.controls.update();
      this.dirty = true;
      return;
    }
    this.flight = { from: this.controls.target.clone(), to, eye: this.camera.position.clone(), eyeTo: eye, at: 0 };
  }

  /** Walk a quarter of the way round, to see the other side of the houses. */
  turn(): void {
    const t = this.controls.target;
    const eyeTo = this.camera.position
      .clone()
      .sub(t)
      .applyAxisAngle(UP, Math.PI / 4)
      .add(t);
    if (this.options.still) {
      this.camera.position.copy(eyeTo);
      this.controls.update();
      this.dirty = true;
    } else this.flight = { from: t.clone(), to: t.clone(), eye: this.camera.position.clone(), eyeTo, at: 0 };
  }

  zoom(factor: number): void {
    const t = this.controls.target;
    const offset = this.camera.position.clone().sub(t);
    const d = Math.min(this.controls.maxDistance, Math.max(this.controls.minDistance, offset.length() * factor));
    const eyeTo = t.clone().add(offset.setLength(d));
    if (this.options.still) {
      this.camera.position.copy(eyeTo);
      this.controls.update();
      this.dirty = true;
    } else this.flight = { from: t.clone(), to: t.clone(), eye: this.camera.position.clone(), eyeTo, at: 0 };
  }

  /** Where a house's label goes on the screen. */
  pin(id: string): Pin | null {
    const a = this.anchors.get(id);
    if (!a) return null;
    const v = a.clone().project(this.camera);
    return {
      x: ((v.x + 1) / 2) * this.width,
      y: ((1 - v.y) / 2) * this.height,
      distance: a.distanceTo(this.camera.position),
      visible: v.z < 1 && v.y > -1 && v.y < 1.02,
    };
  }

  /** The part of the window no panel covers. */
  get free(): { left: number; right: number; bottom: number } {
    const { left, right, bottom } = this.inset;
    return { left, right: this.width - right, bottom: this.height - bottom };
  }

  private readonly tick = (now: number): void => {
    this.frame = requestAnimationFrame(this.tick);
    const dt = Math.min((now - this.last) / 1000, 0.1);
    this.last = now;
    if (document.hidden) return;
    if (this.flight) {
      const f = this.flight;
      f.at = Math.min(1, f.at + dt / 0.9);
      const k = 1 - (1 - f.at) ** 3;
      this.controls.target.lerpVectors(f.from, f.to, k);
      this.camera.position.lerpVectors(f.eye, f.eyeTo, k);
      if (f.at >= 1) this.flight = null;
      this.dirty = true;
    }
    this.controls.update();
    if (!this.options.still && (this.travellers.length || this.lanterns.length)) {
      this.place(dt);
      for (const [i, l] of this.lanterns.entries()) l.position.y = l.userData.y + Math.sin(now / 700 + i) * 0.22;
      this.dirty = true;
    }
    if (!this.dirty) return;
    this.dirty = false;
    this.renderer.render(this.scene, this.camera);
    this.options.onFrame();
  };

  refresh(): void {
    this.dirty = true;
  }

  dispose(): void {
    cancelAnimationFrame(this.frame);
    for (const f of this.cleanups) f();
    this.controls.dispose();
    this.clear(this.world);
    this.clear(this.signals);
    this.clear(this.roads);
    this.renderer.dispose();
  }
}

/** Can this browser draw it? If not, the list beside the map does everything the map does. */
export function canDraw(): boolean {
  try {
    const gl = document.createElement("canvas").getContext("webgl2");
    gl?.getExtension("WEBGL_lose_context")?.loseContext();
    return !!gl;
  } catch {
    return false;
  }
}
