"use client";

import React, { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { Volume2, VolumeX } from "lucide-react";

interface MiniRobotGuideProps {
  message: string;
  lang?: string;
  compact?: boolean;
  autoSpeak?: boolean;
  pointDirection?: "down" | "up" | "none";
  className?: string;
}

export function MiniRobotGuide({
  message,
  lang = "en-US",
  compact = false,
  autoSpeak = true,
  pointDirection = "down",
  className = "",
}: MiniRobotGuideProps) {
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [autoplayBlocked, setAutoplayBlocked] = useState(false);
  const [hasWebGL, setHasWebGL] = useState<boolean | null>(null);
  const [reducedMotion, setReducedMotion] = useState(false);

  const stageRef = useRef<HTMLDivElement | null>(null);
  const speakingRef = useRef(false);
  speakingRef.current = isSpeaking;
  const pointDirRef = useRef(pointDirection);
  pointDirRef.current = pointDirection;

  const speakMessage = () => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      setAutoplayBlocked(true);
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(message);
      utterance.lang = lang || "en-US";
      utterance.rate = 1.0;
      utterance.pitch = 1.08;
      utterance.onstart = () => {
        setIsSpeaking(true);
        setAutoplayBlocked(false);
      };
      utterance.onend = () => setIsSpeaking(false);
      utterance.onerror = () => {
        setIsSpeaking(false);
        setAutoplayBlocked(true);
      };
      window.speechSynthesis.speak(utterance);
      setTimeout(() => {
        if (typeof window !== "undefined" && "speechSynthesis" in window && !window.speechSynthesis.speaking) {
          setAutoplayBlocked(true);
        }
      }, 450);
    } catch {
      setIsSpeaking(false);
      setAutoplayBlocked(true);
    }
  };

  useEffect(() => {
    try {
      const canvas = document.createElement("canvas");
      const gl = !!(
        window.WebGLRenderingContext &&
        (canvas.getContext("webgl") || canvas.getContext("experimental-webgl"))
      );
      setHasWebGL(gl);
    } catch {
      setHasWebGL(false);
    }
    if (typeof window !== "undefined") {
      const media = window.matchMedia("(prefers-reduced-motion: reduce)");
      setReducedMotion(media.matches);
      const onChange = (e: MediaQueryListEvent) => setReducedMotion(e.matches);
      media.addEventListener("change", onChange);
      return () => media.removeEventListener("change", onChange);
    }
  }, []);

  useEffect(() => {
    if (!autoSpeak) return;
    speakMessage();
    return () => {
      if (typeof window !== "undefined" && "speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, [message, lang, autoSpeak]);

  useEffect(() => {
    if (hasWebGL !== true || !stageRef.current) return;
    const container = stageRef.current;
    const width = container.clientWidth || (compact ? 96 : 140);
    const height = container.clientHeight || (compact ? 96 : 140);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 50);
    camera.position.set(0, 0.15, 3.6);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: "high-performance" });
    } catch {
      setHasWebGL(false);
      return;
    }
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const ambient = new THREE.AmbientLight(0xffffff, 1.35);
    scene.add(ambient);
    const keyLight = new THREE.DirectionalLight(0xffffff, 2.2);
    keyLight.position.set(2.2, 3.2, 3.0);
    scene.add(keyLight);
    const rimLight = new THREE.DirectionalLight(0x38bdf8, 1.6);
    rimLight.position.set(-2.5, 1.5, -1.5);
    scene.add(rimLight);

    const pearlMat = new THREE.MeshStandardMaterial({ color: 0xf8fafc, roughness: 0.22, metalness: 0.12 });
    const navyMat = new THREE.MeshStandardMaterial({ color: 0x0f172a, roughness: 0.35, metalness: 0.45 });
    const skyMat = new THREE.MeshStandardMaterial({ color: 0x0284c7, roughness: 0.25, metalness: 0.35 });
    const cyanGlowMat = new THREE.MeshStandardMaterial({
      color: 0x22d3ee,
      emissive: 0x06b6d4,
      emissiveIntensity: 1.4,
      roughness: 0.15,
    });

    const robot = new THREE.Group();
    scene.add(robot);

    // Floating cyan halo / antenna orb
    const halo = new THREE.Mesh(new THREE.TorusGeometry(0.26, 0.032, 14, 36), cyanGlowMat);
    halo.rotation.x = Math.PI / 2.2;
    halo.position.set(0, 0.92, 0);
    robot.add(halo);

    // Sleek rounded capsule head (distinct from main humanoid robot)
    const headGroup = new THREE.Group();
    headGroup.position.set(0, 0.42, 0);
    robot.add(headGroup);

    const headMesh = new THREE.Mesh(new THREE.SphereGeometry(0.46, 32, 24), pearlMat);
    headMesh.scale.set(1.12, 0.88, 0.95);
    headGroup.add(headMesh);

    const visor = new THREE.Mesh(new THREE.SphereGeometry(0.41, 28, 20), navyMat);
    visor.scale.set(1.02, 0.62, 0.55);
    visor.position.set(0, 0.02, 0.24);
    headGroup.add(visor);

    const eyeGeo = new THREE.SphereGeometry(0.068, 16, 16);
    const leftEye = new THREE.Mesh(eyeGeo, cyanGlowMat);
    leftEye.position.set(-0.15, 0.06, 0.45);
    headGroup.add(leftEye);

    const rightEye = new THREE.Mesh(eyeGeo, cyanGlowMat);
    rightEye.position.set(0.15, 0.06, 0.45);
    headGroup.add(rightEye);

    const mouthMesh = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.035, 0.03), cyanGlowMat);
    mouthMesh.position.set(0, -0.1, 0.45);
    headGroup.add(mouthMesh);

    // Ear pods
    const earGeo = new THREE.CylinderGeometry(0.1, 0.1, 0.09, 16);
    earGeo.rotateZ(Math.PI / 2);
    const leftEar = new THREE.Mesh(earGeo, skyMat);
    leftEar.position.set(-0.52, 0.02, 0);
    headGroup.add(leftEar);
    const rightEar = new THREE.Mesh(earGeo, skyMat);
    rightEar.position.set(0.52, 0.02, 0);
    headGroup.add(rightEar);

    // Compact tapered hover-pod torso
    const torso = new THREE.Mesh(new THREE.CylinderGeometry(0.34, 0.22, 0.56, 28), pearlMat);
    torso.position.set(0, -0.24, 0);
    robot.add(torso);

    const chestBadge = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.04, 20), cyanGlowMat);
    chestBadge.rotation.x = Math.PI / 2;
    chestBadge.position.set(0, -0.18, 0.31);
    robot.add(chestBadge);

    const hoverRing = new THREE.Mesh(new THREE.TorusGeometry(0.24, 0.035, 14, 32), skyMat);
    hoverRing.rotation.x = Math.PI / 2;
    hoverRing.position.set(0, -0.64, 0);
    robot.add(hoverRing);

    // Left arm: pointing gesture toward Start Conversation button
    const leftArmGroup = new THREE.Group();
    leftArmGroup.position.set(-0.42, -0.12, 0.05);
    robot.add(leftArmGroup);
    const leftArm = new THREE.Mesh(new THREE.CapsuleGeometry(0.065, 0.28, 8, 12), skyMat);
    leftArm.position.set(0, -0.16, 0.06);
    leftArmGroup.add(leftArm);
    const leftHand = new THREE.Mesh(new THREE.SphereGeometry(0.08, 14, 14), cyanGlowMat);
    leftHand.position.set(0, -0.34, 0.1);
    leftArmGroup.add(leftHand);

    // Right arm: friendly waving gesture
    const rightArmGroup = new THREE.Group();
    rightArmGroup.position.set(0.42, -0.12, 0.05);
    robot.add(rightArmGroup);
    const rightArm = new THREE.Mesh(new THREE.CapsuleGeometry(0.065, 0.28, 8, 12), skyMat);
    rightArm.position.set(0, 0.14, 0.04);
    rightArmGroup.add(rightArm);
    const rightHand = new THREE.Mesh(new THREE.SphereGeometry(0.08, 14, 14), pearlMat);
    rightHand.position.set(0, 0.32, 0.06);
    rightArmGroup.add(rightHand);

    let frameId = 0;
    const startMs = performance.now();
    const animate = () => {
      const t = (performance.now() - startMs) / 1000;
      if (!reducedMotion) {
        robot.position.y = Math.sin(t * 2.4) * 0.06;
        halo.rotation.z = t * 0.9;
        headGroup.rotation.y = Math.sin(t * 1.1) * 0.12;
        headGroup.rotation.x = speakingRef.current ? Math.sin(t * 5.5) * 0.05 : Math.sin(t * 0.9) * 0.04;

        // Blink every ~3.4s
        const blinkPhase = t % 3.4;
        const eyeScaleY = blinkPhase > 3.22 ? 0.12 : 1.0;
        leftEye.scale.y = eyeScaleY;
        rightEye.scale.y = eyeScaleY;

        // Speaking mouth pulse
        mouthMesh.scale.y = speakingRef.current ? 1.0 + Math.abs(Math.sin(t * 14.0)) * 2.1 : 1.0;

        // Friendly wave
        rightArmGroup.rotation.z = -0.35 + Math.sin(t * 4.2) * 0.32;

        // Pointing gesture toward Start Conversation
        if (pointDirRef.current === "up") {
          leftArmGroup.rotation.z = 2.4 + Math.sin(t * 3.0) * 0.12;
          leftArmGroup.rotation.x = -0.45;
        } else {
          leftArmGroup.rotation.z = 0.25 + Math.sin(t * 3.0) * 0.12;
          leftArmGroup.rotation.x = -0.55;
        }
      }
      renderer.render(scene, camera);
      frameId = requestAnimationFrame(animate);
    };
    frameId = requestAnimationFrame(animate);

    return () => {
      cancelAnimationFrame(frameId);
      renderer.dispose();
      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [hasWebGL, compact, reducedMotion]);

  return (
    <div className={`flex flex-col items-center text-center ${className}`} data-guide-robot="3d-mini-guide">
      <div
        className={`bm-mini-robot ${isSpeaking ? "bm-mini-robot-speaking" : ""} ${
          compact ? "w-24 h-24" : "w-32 h-32 sm:w-36 sm:h-36"
        } relative select-none flex items-center justify-center`}
        aria-hidden="true"
      >
        {hasWebGL === true ? (
          <div ref={stageRef} className="w-full h-full" />
        ) : (
          <svg viewBox="0 0 120 120" className="w-full h-full drop-shadow-md">
            <ellipse cx="60" cy="14" rx="18" ry="4.5" fill="none" stroke="#22d3ee" strokeWidth="3" className="bm-mini-robot-glow" />
            <ellipse cx="60" cy="44" rx="31" ry="24" fill="#f8fafc" stroke="#0284c7" strokeWidth="3" />
            <rect x="37" y="32" width="46" height="20" rx="10" fill="#0f172a" />
            <circle cx="49" cy="41" r="4.3" fill="#22d3ee" className="bm-mini-robot-eye" />
            <circle cx="71" cy="41" r="4.3" fill="#22d3ee" className="bm-mini-robot-eye" />
            <rect
              x="51"
              y="47"
              width="18"
              height={isSpeaking ? "4.5" : "2.5"}
              rx="1.5"
              fill="#22d3ee"
              className={isSpeaking ? "bm-mini-robot-mouth" : ""}
            />
            <path d="M40 70 L80 70 L72 102 L48 102 Z" fill="#f8fafc" stroke="#0284c7" strokeWidth="3" />
            <circle cx="60" cy="84" r="6" fill="#22d3ee" />
            <path d="M40 75 L24 94" stroke="#0284c7" strokeWidth="5" strokeLinecap="round" />
            <circle cx="23" cy="96" r="4.5" fill="#22d3ee" />
            <g className="bm-mini-robot-wave">
              <path d="M80 75 Q98 62 96 44" fill="none" stroke="#0284c7" strokeWidth="5" strokeLinecap="round" />
              <circle cx="96" cy="42" r="4.5" fill="#f8fafc" stroke="#0284c7" strokeWidth="2" />
            </g>
          </svg>
        )}
      </div>

      <div className="mt-2 rounded-2xl border border-sky-200 bg-sky-50/95 px-4 py-2.5 text-xs sm:text-sm text-slate-700 shadow-xs max-w-md">
        <p className="leading-relaxed">{message}</p>
        {autoplayBlocked && (
          <button
            type="button"
            onClick={speakMessage}
            className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-white border border-sky-300 px-3 py-1 text-xs font-semibold text-sky-700 hover:bg-sky-100 transition-colors"
          >
            <Volume2 size={14} aria-hidden="true" />
            Play Welcome Audio
          </button>
        )}
        {!autoplayBlocked && isSpeaking && (
          <button
            type="button"
            onClick={() => {
              if (typeof window !== "undefined" && "speechSynthesis" in window) {
                window.speechSynthesis.cancel();
              }
              setIsSpeaking(false);
            }}
            className="mt-1.5 inline-flex items-center gap-1 text-[11px] font-medium text-sky-700 hover:underline"
          >
            <VolumeX size={12} aria-hidden="true" />
            Mute Guide Audio
          </button>
        )}
      </div>
    </div>
  );
}
