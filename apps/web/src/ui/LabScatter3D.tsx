// Interactive 3D CIELAB scatter of the calibration strips (three.js).
// Axes: a* (x), L* (y), b* (z). Each point is drawn in its own measured colour.
import { useEffect, useRef } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Vec3 } from "../engine/colour";

export interface LabPoint { lab: Vec3; rgb: Vec3; label: string }

export default function LabScatter3D({ points, highlight, path }: { points: LabPoint[]; highlight?: Vec3 | null; path?: Vec3[] }) {
  const host = useRef<HTMLDivElement>(null);
  const hiRef = useRef<THREE.Mesh | null>(null);

  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      el.textContent = "WebGL is not available in this browser; the 3D view is disabled.";
      return;
    }
    const w = el.clientWidth || 600, h = el.clientHeight || 380;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.setSize(w, h);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, w / h, 0.1, 1000);
    // Centre on the data
    const c = points.reduce((s, p) => [s[0] + p.lab[1], s[1] + p.lab[0], s[2] + p.lab[2]], [0, 0, 0]).map((v) => v / Math.max(points.length, 1));
    const centre = new THREE.Vector3(c[0], c[1], c[2]);
    camera.position.set(centre.x + 70, centre.y + 40, centre.z + 90);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.target.copy(centre);
    controls.enableDamping = true;

    scene.add(new THREE.AmbientLight(0xffffff, 0.9));
    const dl = new THREE.DirectionalLight(0xffffff, 0.8);
    dl.position.set(1, 2, 1.5);
    scene.add(dl);

    const geo = new THREE.SphereGeometry(0.9, 14, 10);
    for (const p of points) {
      const m = new THREE.Mesh(geo, new THREE.MeshLambertMaterial({ color: new THREE.Color(p.rgb[0] / 255, p.rgb[1] / 255, p.rgb[2] / 255) }));
      m.position.set(p.lab[1], p.lab[0], p.lab[2]);
      scene.add(m);
    }
    if (path && path.length > 1) {
      const g = new THREE.BufferGeometry().setFromPoints(path.map((l) => new THREE.Vector3(l[1], l[0], l[2])));
      scene.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color: 0x888888 })));
    }
    // Axes through the centre
    const axis = (dir: THREE.Vector3, color: number) => {
      const g = new THREE.BufferGeometry().setFromPoints([centre.clone().addScaledVector(dir, -40), centre.clone().addScaledVector(dir, 40)]);
      scene.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color })));
    };
    axis(new THREE.Vector3(1, 0, 0), 0xd1495b); // a*
    axis(new THREE.Vector3(0, 1, 0), 0x777777); // L*
    axis(new THREE.Vector3(0, 0, 1), 0xe0a100); // b*

    const hi = new THREE.Mesh(new THREE.SphereGeometry(1.8, 18, 12), new THREE.MeshBasicMaterial({ color: 0x111111, wireframe: true }));
    hi.visible = false;
    scene.add(hi);
    hiRef.current = hi;

    let raf = 0;
    const loop = () => { controls.update(); renderer.render(scene, camera); raf = requestAnimationFrame(loop); };
    loop();
    const ro = new ResizeObserver(() => {
      const W = el.clientWidth, H = el.clientHeight;
      if (!W || !H) return;
      renderer.setSize(W, H);
      camera.aspect = W / H;
      camera.updateProjectionMatrix();
    });
    ro.observe(el);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      controls.dispose();
      scene.traverse((o) => {
        const m = o as THREE.Mesh;
        m.geometry?.dispose?.();
        const mat = m.material as THREE.Material | THREE.Material[] | undefined;
        if (Array.isArray(mat)) mat.forEach((x) => x.dispose()); else mat?.dispose?.();
      });
      renderer.dispose();
      renderer.domElement.remove();
      hiRef.current = null;
    };
  }, [points, path]);

  useEffect(() => {
    const hi = hiRef.current;
    if (!hi) return;
    hi.visible = !!highlight;
    if (highlight) hi.position.set(highlight[1], highlight[0], highlight[2]);
  }, [highlight]);

  return <div ref={host} className="twin" style={{ height: 380 }} role="img" aria-label="3D CIELAB scatter of calibration strips: a* horizontal, L* vertical, b* depth. Drag to rotate." />;
}
