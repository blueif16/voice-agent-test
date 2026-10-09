import React from 'react';
import type { Emotion } from '../App';

type OrbMood = 'idle' | 'connecting' | 'listening' | 'agent' | 'user' | 'error';

interface AmbientOrbProps {
  mood: OrbMood;
  /** Última emoción detectada del deudor. Se mantiene entre turnos de escucha para dar sensación de memoria. */
  emotion?: Emotion | null;
}

// Emoción → sesgo de paleta. Se mantiene de baja saturación: el cambio debe sentirse
// en la visión periférica, nunca percibirse de forma explícita por el operador.
const EMOTION_PALETTE: Record<Emotion, { a: string; b: string; c: string }> = {
  neutral: { a: '#d8a3c2', b: '#a071b8', c: '#6b5c92' }, // rosa-berenjena por defecto
  anxious: { a: '#c5a8de', b: '#8a78c0', c: '#5b6098' }, // más fría, tiende al violeta
  confused: { a: '#dfb89c', b: '#b08a82', c: '#8a6b78' }, // ámbar-malva más cálido
  angry:   { a: '#d893a8', b: '#a8557a', c: '#7a3a5a' }, // rosa profundo, sin rojo real
};

/**
 * Luz ambiental rosa/púrpura a la deriva. Tres manchas radiales difuminadas y superpuestas
 * flotan de forma independiente; el "mood" aumenta la intensidad general (saturación
 * y escala) sin cambiar la paleta — salvo los errores, que pasan
 * a un rojo rosado cálido.
 *
 * El orbe queda detrás de todo lo demás, a sangre completa, con pointer-events: none.
 */
export default function AmbientOrb({ mood, emotion }: AmbientOrbProps) {
  // Solo fondo — nunca debe competir con el orbe central del canvas.
  // La intensidad se limita a valores bajos; el pulso visible proviene del canvas, no del
  // resplandor de fondo.
  const intensity =
    mood === 'agent' ? 0.55 :
    mood === 'user' ? 0.48 :
    mood === 'listening' ? 0.42 :
    mood === 'connecting' ? 0.4 :
    mood === 'error' ? 0.5 :
    0.32; // reposo

  const speed =
    mood === 'agent' ? '9s' :
    mood === 'user' ? '11s' :
    mood === 'connecting' ? '7s' :
    mood === 'listening' ? '16s' :
    '22s';

  // Paleta más crepuscular — inclinada hacia rosa apagado y berenjena, menos caramelo.
  // Fuera de los errores, la paleta se sesga según la *última* emoción detectada.
  // Durante la escucha tranquila el sesgo persiste a plena saturación (la
  // atenuación de intensidad de abajo hace que se sienta como una respiración contenida y no como
  // un nuevo tinte). Cuando el usuario habla se hereda el mismo tinte emocional para que la
  // dimensión cromática se perciba continua entre el habla y la pausa.
  const emotionPalette = EMOTION_PALETTE[emotion ?? 'neutral'];
  const palette = mood === 'error'
    ? { a: '#d96788', b: '#a23652', c: '#7a3046' }
    : emotionPalette;

  return (
    <div className="fixed inset-0 -z-10 overflow-hidden pointer-events-none">
      {/* Nube grande superior derecha — la mancha principal */}
      <div
        className="absolute"
        style={{
          top: '-22%',
          right: '-18%',
          width: '78vw',
          height: '78vw',
          maxWidth: '1200px',
          maxHeight: '1200px',
          background: `radial-gradient(circle at 38% 38%, ${palette.a} 0%, ${palette.b} 38%, transparent 70%)`,
          filter: `blur(${170 / Math.max(intensity, 0.35)}px) saturate(${85 + intensity * 25}%)`,
          opacity: 0.5 * intensity,
          animation: `float-slow ${speed} ease-in-out infinite`,
          willChange: 'transform, opacity',
        }}
      />
      {/* Eco inferior izquierdo */}
      <div
        className="absolute"
        style={{
          bottom: '-25%',
          left: '-15%',
          width: '60vw',
          height: '60vw',
          maxWidth: '900px',
          maxHeight: '900px',
          background: `radial-gradient(circle at 50% 50%, ${palette.c} 0%, ${palette.b} 50%, transparent 75%)`,
          filter: `blur(${200 / Math.max(intensity, 0.35)}px) saturate(${80 + intensity * 25}%)`,
          opacity: 0.36 * intensity,
          animation: `float-medium ${speed} ease-in-out infinite reverse`,
          animationDelay: '-3s',
          willChange: 'transform, opacity',
        }}
      />
      {/* Acento central — solo visible cuando está activo */}
      <div
        className="absolute"
        style={{
          top: '30%',
          left: '50%',
          width: '40vw',
          height: '40vw',
          maxWidth: '700px',
          maxHeight: '700px',
          transform: 'translateX(-50%)',
          background: `radial-gradient(circle at 50% 50%, ${palette.a} 0%, transparent 60%)`,
          filter: `blur(${130 / Math.max(intensity, 0.35)}px)`,
          opacity: intensity > 0.5 ? (intensity - 0.45) * 0.45 : 0,
          transition: 'opacity 700ms ease',
          animation: `breathe ${speed} ease-in-out infinite`,
          willChange: 'opacity',
        }}
      />

      {/* Destello a lo largo del borde superior — da a la página un techo brillante */}
      <div
        className="absolute inset-x-0 top-0 h-40 pointer-events-none"
        style={{
          background:
            'linear-gradient(180deg, rgba(255,255,255,0.55) 0%, rgba(255,255,255,0) 100%)',
        }}
      />

      {/* Grano */}
      <div
        className="absolute inset-0 opacity-[0.07] mix-blend-overlay"
        style={{
          backgroundImage:
            "url(\"data:image/svg+xml;utf8,<svg viewBox='0 0 240 240' xmlns='http://www.w3.org/2000/svg'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='3' stitchTiles='stitch'/></filter><rect width='100%' height='100%' filter='url(%23n)' opacity='0.55'/></svg>\")",
        }}
      />
    </div>
  );
}
