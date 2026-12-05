// Conceptual 3D digital twin of a glucose-sensing smart contact lens (three.js).
// CONCEPTUAL ENGINEERING VISUALISATION — not a manufactured or validated device design.
// Component placement follows the general layout of published soft smart lenses
// (peripheral electronics outside the optical zone, ring antenna near the rim).
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

export const LENS_COMPONENTS = [
  { id: "optical", name: "Optical zone (kept clear)", color: 0x9ec9e8, note: "Central ~8 mm kept free of opaque parts to preserve vision." },
  { id: "sensor", name: "Glucose sensing electrode", color: 0x5fb3ac, note: "GOx / Prussian-blue working + reference electrodes facing the tear film." },
  { id: "antenna", name: "Flexible loop antenna", color: 0xd4a94f, note: "13.56 MHz NFC coil near the rim for inductive power + data." },
  { id: "chip", name: "Wireless / readout IC", color: 0x7d8da3, note: "Potentiostat, ADC and NFC front end (peripheral, opaque)." },
  { id: "electronics", name: "Interconnects & temperature sensor", color: 0xb08bd8, note: "Stretchable traces; on-lens thermistor for compensation." },
  { id: "encapsulation", name: "Protective encapsulation", color: 0xdfe8f2, note: "Biocompatible, oxygen-permeable hydrogel/silicone layers." },
  { id: "interface", name: "Tear-fluid interface window", color: 0x4f8fd8, note: "Permselective membrane exposing the sensor to tear fluid." },
] as const;
export type LensComponentId = (typeof LENS_COMPONENTS)[number]["id"];

export default function LensTwin({ exploded, isolate, signal }: { exploded: number; isolate: LensComponentId | null; signal: number }) {
  const ref = useRef<HTMLDivElement>(null);
  const api = useRef<{ setExploded: (e: number) => void; setIsolate: (i: LensComponentId | null) => void; setSignal: (s: number) => void } | null>(null);
  const [webgl, setWebgl] = useState(true);

  useEffect(() => {
    const el = ref.current!;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    } catch {
      setWebgl(false);
      return;
    }
    renderer.setPixelRatio(Math.min(2, window.devicePixelRatio));
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(38, 4 / 3, 0.1, 100);
    camera.position.set(0, -9, 15);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.minDistance = 8; controls.maxDistance = 40;
    scene.add(new THREE.AmbientLight(0xffffff, 0.55));
    const key = new THREE.DirectionalLight(0xffffff, 1.1); key.position.set(5, -6, 10); scene.add(key);
    const rim = new THREE.DirectionalLight(0x88aaff, 0.5); rim.position.set(-6, 6, -4); scene.add(rim);

    // Lens geometry: spherical cap, ~14 mm diameter, units = mm
    const R = 8.6, D = 14;
    const theta = Math.asin(D / 2 / R);
    const groups: Record<string, THREE.Object3D> = {};
    const baseZ: Record<string, number> = {};
    const add = (id: string, obj: THREE.Object3D, z: number) => { obj.position.z = z; groups[id] = obj; baseZ[id] = z; scene.add(obj); };
    const mat = (c: number, o = 1, extra: THREE.MeshStandardMaterialParameters = {}) =>
      new THREE.MeshStandardMaterial({ color: c, transparent: o < 1, opacity: o, roughness: 0.35, metalness: 0.05, side: THREE.DoubleSide, ...extra });
    const cap = (r: number, t0: number, t1: number, m: THREE.Material) => {
      const g = new THREE.SphereGeometry(r, 96, 32, 0, Math.PI * 2, t0, t1 - t0);
      const mesh = new THREE.Mesh(g, m);
      mesh.rotation.x = -Math.PI / 2; mesh.position.z = -r * Math.cos(theta);
      const holder = new THREE.Group(); holder.add(mesh); return holder;
    };
    add("encapsulation", cap(R + 0.12, 0, theta, mat(0xdfe8f2, 0.18, { roughness: 0.1 })), 0);
    add("optical", cap(R, 0, theta * 0.55, mat(0x9ec9e8, 0.35)), 0);
    const ringAt = (frac: number, w: number, c: number) => {
      const t = theta * frac;
      const r = R * Math.sin(t);
      const g = new THREE.TorusGeometry(r, w, 12, 160);
      const m = new THREE.Mesh(g, mat(c, 1, { metalness: 0.6, roughness: 0.3 }));
      m.position.z = R * Math.cos(t) - R * Math.cos(theta);
      const h = new THREE.Group(); h.add(m); return h;
    };
    add("antenna", (() => { const g = new THREE.Group(); for (const f of [0.9, 0.93, 0.96]) g.add(ringAt(f, 0.06, 0xd4a94f)); return g; })(), 0);
    const chip = new THREE.Mesh(new THREE.BoxGeometry(1.6, 1.0, 0.25), mat(0x7d8da3, 1, { metalness: 0.4 }));
    const tc = theta * 0.78; chip.position.set(0, -R * Math.sin(tc), R * Math.cos(tc) - R * Math.cos(theta)); chip.rotation.x = -tc;
    add("chip", (() => { const g = new THREE.Group(); g.add(chip); return g; })(), 0);
    const sensorMat = mat(0x5fb3ac, 1, { emissive: new THREE.Color(0x0f4d48), emissiveIntensity: 0.4 });
    const sensor = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.7, 0.12), sensorMat);
    sensor.position.set(0, R * Math.sin(tc), R * Math.cos(tc) - R * Math.cos(theta)); sensor.rotation.x = tc;
    add("sensor", (() => { const g = new THREE.Group(); g.add(sensor); return g; })(), 0);
    const win = new THREE.Mesh(new THREE.BoxGeometry(1.8, 1.0, 0.04), mat(0x4f8fd8, 0.55));
    win.position.copy(sensor.position); win.position.z -= 0.15; win.rotation.x = tc;
    add("interface", (() => { const g = new THREE.Group(); g.add(win); return g; })(), 0);
    const traces = new THREE.Group();
    for (const side of [-1, 1]) {
      const pts = Array.from({ length: 40 }, (_, i) => {
        const a = Math.PI / 2 + side * (i / 39) * Math.PI;
        const r = R * Math.sin(theta * 0.8);
        return new THREE.Vector3(r * Math.cos(a), r * Math.sin(a), R * Math.cos(theta * 0.8) - R * Math.cos(theta));
      });
      traces.add(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts), 80, 0.04, 6), mat(0xb08bd8)));
    }
    const thermistor = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.25, 0.15, 20), mat(0xb08bd8));
    thermistor.position.set(R * Math.sin(tc), 0, R * Math.cos(tc) - R * Math.cos(theta)); thermistor.rotation.x = Math.PI / 2;
    traces.add(thermistor);
    add("electronics", traces, 0);

    const offsets: Record<string, number> = { encapsulation: 3.2, optical: 0, antenna: 1.6, electronics: 0.8, chip: 2.4, sensor: -1.0, interface: -2.0 };
    let exp = 0; let iso: string | null = null; let sig = 0;
    api.current = {
      setExploded: (e) => { exp = e; },
      setIsolate: (i) => { iso = i; },
      setSignal: (s) => { sig = s; },
    };
    const resize = () => {
      const w = el.clientWidth, h = el.clientHeight;
      renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
    };
    resize();
    const ro = new ResizeObserver(resize); ro.observe(el);
    let raf = 0;
    const loop = () => {
      for (const [id, g] of Object.entries(groups)) {
        const target = baseZ[id] + exp * offsets[id];
        g.position.z += (target - g.position.z) * 0.15;
        g.visible = iso === null || id === iso;
      }
      sensorMat.emissiveIntensity = 0.25 + 0.9 * Math.min(1, Math.max(0, sig));
      controls.update();
      renderer.render(scene, camera);
      raf = requestAnimationFrame(loop);
    };
    loop();
    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); controls.dispose(); renderer.dispose();
      scene.traverse((o) => { if (o instanceof THREE.Mesh) { o.geometry.dispose(); (o.material as THREE.Material).dispose(); } });
      el.removeChild(renderer.domElement);
    };
  }, []);

  useEffect(() => { api.current?.setExploded(exploded); }, [exploded]);
  useEffect(() => { api.current?.setIsolate(isolate); }, [isolate]);
  useEffect(() => { api.current?.setSignal(signal); }, [signal]);

  return (
    <div className="twin" ref={ref} aria-label="Interactive 3D conceptual model of a smart contact lens. Drag to rotate, scroll to zoom." role="img">
      {!webgl && <div className="empty" style={{ color: "#9fb0c6" }}>WebGL is unavailable in this browser.</div>}
      <div className="twin-label">Conceptual engineering visualisation · not a manufactured or validated medical device</div>
    </div>
  );
}
