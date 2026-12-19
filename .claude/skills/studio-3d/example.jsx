// Example: crates fall onto a floor (rapier physics), glowing orbs get bloom and a vignette (postprocessing).
import { Canvas } from '@react-three/fiber';
import { Physics, RigidBody } from '@react-three/rapier';
import { EffectComposer, Bloom, Vignette } from '@react-three/postprocessing';

const crates = Array.from({ length: 12 }, (_, i) => [((i * 37) % 7) / 2 - 1.5, 3 + i * 0.7, ((i * 53) % 5) / 2 - 1]);

export default function Scene() {
  return (
    <Canvas shadows camera={{ position: [6, 5, 8], fov: 40 }} gl={{ preserveDrawingBuffer: true }}>
      <color attach="background" args={['#0b0f1a']} />
      <ambientLight intensity={0.4} />
      <directionalLight position={[5, 8, 4]} intensity={2.5} castShadow />
      <Physics gravity={[0, -9.81, 0]}>
        {crates.map((p, i) => (
          <RigidBody key={i} position={p} rotation={[i, i * 0.5, 0]} colliders="cuboid">
            <mesh castShadow><boxGeometry args={[0.7, 0.7, 0.7]} /><meshStandardMaterial color={i % 3 ? '#c98b4f' : '#8a5a2b'} /></mesh>
          </RigidBody>
        ))}
        {[-2, 0, 2].map((x, i) => (
          <RigidBody key={'orb' + i} position={[x, 6 + i, 0.5]} colliders="ball" restitution={0.8}>
            <mesh><sphereGeometry args={[0.35, 32, 16]} /><meshStandardMaterial color="#ffb347" emissive="#ff7a00" emissiveIntensity={4} toneMapped={false} /></mesh>
          </RigidBody>
        ))}
        <RigidBody type="fixed"><mesh receiveShadow position={[0, -0.25, 0]}><boxGeometry args={[14, 0.5, 14]} /><meshStandardMaterial color="#2a3142" /></mesh></RigidBody>
      </Physics>
      <EffectComposer>
        <Bloom intensity={1.4} luminanceThreshold={0.7} mipmapBlur />
        <Vignette darkness={0.65} />
      </EffectComposer>
    </Canvas>
  );
}
