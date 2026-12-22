"use client";

import { Float, Sparkles } from "@react-three/drei";
import { Canvas, useFrame } from "@react-three/fiber";
import { Suspense, useEffect, useRef, useState } from "react";
import * as THREE from "three";

function ArchitecturalRings({ pointer }: { pointer: { x: number; y: number } }) {
  const groupRef = useRef<THREE.Group>(null);
  const innerKeyRef = useRef<THREE.Mesh>(null);
  const frameRef = useRef<THREE.Mesh>(null);

  useFrame((state, delta) => {
    const t = state.clock.elapsedTime;
    if (groupRef.current) {
      groupRef.current.rotation.y = THREE.MathUtils.lerp(
        groupRef.current.rotation.y,
        pointer.x * 0.28 + Math.sin(t * 0.25) * 0.08,
        delta * 2.5
      );
      groupRef.current.rotation.x = THREE.MathUtils.lerp(
        groupRef.current.rotation.x,
        -pointer.y * 0.18 + Math.cos(t * 0.2) * 0.05,
        delta * 2.5
      );
    }
    if (innerKeyRef.current) {
      innerKeyRef.current.rotation.y += delta * 0.35;
      innerKeyRef.current.rotation.z = Math.sin(t * 0.6) * 0.12;
    }
    if (frameRef.current) {
      frameRef.current.rotation.z -= delta * 0.08;
    }
  });

  return (
    <group ref={groupRef} position={[2.2, 0.25, -0.5]}>
      <Float speed={1.5} rotationIntensity={0.25} floatIntensity={0.55}>
        <mesh ref={frameRef} rotation={[0.45, 0.2, 0]}>
          <torusGeometry args={[1.65, 0.022, 20, 96]} />
          <meshStandardMaterial
            color="#D4AF37"
            metalness={0.92}
            roughness={0.18}
            emissive="#4a3808"
            emissiveIntensity={0.25}
          />
        </mesh>

        <mesh rotation={[-0.55, 0.4, 0.2]}>
          <torusGeometry args={[1.28, 0.018, 16, 80]} />
          <meshStandardMaterial color="#E8CE7A" metalness={0.85} roughness={0.22} />
        </mesh>

        <mesh ref={innerKeyRef}>
          <octahedronGeometry args={[0.58, 0]} />
          <meshPhysicalMaterial
            color="#11203B"
            metalness={0.65}
            roughness={0.12}
            clearcoat={1}
            clearcoatRoughness={0.1}
            reflectivity={0.95}
          />
        </mesh>

        <mesh rotation={[0.3, 0.5, 0]}>
          <octahedronGeometry args={[0.74, 0]} />
          <meshStandardMaterial color="#D4AF37" wireframe transparent opacity={0.42} />
        </mesh>
      </Float>
    </group>
  );
}

function FloatingArchitecturalLouvers({ pointer }: { pointer: { x: number; y: number } }) {
  const ref = useRef<THREE.Group>(null);
  useFrame((_, delta) => {
    if (!ref.current) return;
    ref.current.position.x = THREE.MathUtils.lerp(
      ref.current.position.x,
      -2.9 + pointer.x * 0.22,
      delta * 2
    );
    ref.current.position.y = THREE.MathUtils.lerp(
      ref.current.position.y,
      -0.8 + pointer.y * 0.16,
      delta * 2
    );
  });

  return (
    <group ref={ref} position={[-2.9, -0.8, -1.8]}>
      {[-0.4, 0, 0.4].map((offset, idx) => (
        <Float key={idx} speed={1.1 + idx * 0.2} floatIntensity={0.3}>
          <mesh position={[offset * 1.4, offset * 0.6, -idx * 0.3]} rotation={[0.2, 0.45, 0.12]}>
            <boxGeometry args={[0.04, 2.2, 0.55]} />
            <meshPhysicalMaterial
              color="#0B1528"
              metalness={0.7}
              roughness={0.2}
              transparent
              opacity={0.55}
            />
          </mesh>
        </Float>
      ))}
    </group>
  );
}

export function HeroScene3D() {
  const [enabled, setEnabled] = useState(false);
  const [pointer, setPointer] = useState({ x: 0, y: 0 });

  useEffect(() => {
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) return;

    try {
      const canvas = document.createElement("canvas");
      const gl = canvas.getContext("webgl2") || canvas.getContext("webgl");
      if (gl) setEnabled(true);
    } catch {
      setEnabled(false);
    }

    const onMove = (e: MouseEvent) => {
      const nx = (e.clientX / window.innerWidth) * 2 - 1;
      const ny = -(e.clientY / window.innerHeight) * 2 + 1;
      setPointer({ x: nx, y: ny });
    };
    window.addEventListener("mousemove", onMove, { passive: true });
    return () => window.removeEventListener("mousemove", onMove);
  }, []);

  if (!enabled) return null;

  return (
    <div className="pointer-events-none absolute inset-0 z-10 opacity-85">
      <Canvas
        dpr={[1, 1.5]}
        camera={{ position: [0, 0, 6.2], fov: 42 }}
        gl={{ alpha: true, antialias: true, powerPreference: "high-performance" }}
      >
        <Suspense fallback={null}>
          <ambientLight intensity={0.7} color="#fff7e6" />
          <directionalLight position={[5, 6, 4]} intensity={2.2} color="#f4e4b0" />
          <pointLight position={[-4, -2, 3]} intensity={1.4} color="#3b68b8" />
          <pointLight position={[2.2, 0.5, 2]} intensity={1.8} color="#d4af37" />

          <ArchitecturalRings pointer={pointer} />
          <FloatingArchitecturalLouvers pointer={pointer} />

          <Sparkles
            count={42}
            scale={[9, 5, 4]}
            size={1.9}
            speed={0.35}
            opacity={0.55}
            color="#E8CE7A"
          />
        </Suspense>
      </Canvas>
    </div>
  );
}
