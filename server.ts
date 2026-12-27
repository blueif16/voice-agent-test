import express, { Request, Response } from 'express';
import path from 'path';
import http from 'http';
import dotenv from 'dotenv';
import { createServer as createViteServer } from 'vite';
import { AccessToken, RoomServiceClient } from 'livekit-server-sdk';

dotenv.config();

const PORT = Number(process.env.PORT) || 3000;
const app = express();

app.use(express.json());

// Registro de cumplimiento en memoria (se conserva; el agente de Python le hará POST).
const complianceLogs: any[] = [];

// Espejo de agent/debtors.py para que el lado de Node pueda adjuntar metadatos a la
// sala de LiveKit. El worker del agente de Python lee `debtorId` de ahí para inicializar
// CallState.debtor.
const DEBTOR_PROFILES: Record<string, {
  name: string;
  amount: string;
  creditor: string;
  ssn: string;
  year: string;
}> = {
  '1': { name: 'John Smith', amount: '$1,450.00', creditor: 'Citibank N.A. (CashRewards Card)', ssn: '4321', year: '1982' },
  '2': { name: 'Emily Davis', amount: '$420.00', creditor: 'Metro Health Emergency Services', ssn: '8812', year: '1994' },
  '3': { name: 'Marcus Vance', amount: '$3,200.00', creditor: 'Capital Auto Finance', ssn: '5678', year: '1975' },
};

const LIVEKIT_URL = process.env.LIVEKIT_URL || '';
const LIVEKIT_API_KEY = process.env.LIVEKIT_API_KEY || '';
const LIVEKIT_API_SECRET = process.env.LIVEKIT_API_SECRET || '';

// RoomServiceClient de LiveKit necesita la variante HTTP de la URL de LiveKit.
const livekitHttpUrl = LIVEKIT_URL.replace(/^ws/, 'http');
const roomService = LIVEKIT_URL && LIVEKIT_API_KEY && LIVEKIT_API_SECRET
  ? new RoomServiceClient(livekitHttpUrl, LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
  : null;

function liveKitConfigured(): boolean {
  return !!(LIVEKIT_URL && LIVEKIT_API_KEY && LIVEKIT_API_SECRET);
}

// ----- API: estado del servidor ---------------------------------------------------

app.get('/api/agent-status', (_req: Request, res: Response) => {
  res.json({
    livekitConfigured: liveKitConfigured(),
    livekitUrl: LIVEKIT_URL || null,
    geminiModel: process.env.GEMINI_MODEL || 'gemini-3.5-flash',
    environment: process.env.NODE_ENV || 'development',
    serverUtc: new Date().toISOString(),
  });
});

// ----- API: token de LiveKit + metadatos de la sala ----------------------------------

app.post('/api/livekit/token', async (req: Request, res: Response) => {
  if (!liveKitConfigured() || !roomService) {
    return res.status(500).json({
      error: 'LiveKit no está configurado. Define LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET.',
    });
  }

  const debtorId = String((req.body?.debtorId as string) || '1');
  const profile = DEBTOR_PROFILES[debtorId];
  if (!profile) {
    return res.status(400).json({ error: `debtorId desconocido: ${debtorId}` });
  }

  const stamp = Date.now().toString(36);
  const roomName = `apex-${debtorId}-${stamp}`;
  const identity = `debtor-${debtorId}-${stamp}`;

  // Crea la sala de antemano para poder adjuntar metadatos. El worker del agente
  // lee ctx.room.metadata para inicializar CallState.debtor.
  const metadata = JSON.stringify({ debtorId, ...profile });
  try {
    await roomService.createRoom({
      name: roomName,
      metadata,
      emptyTimeout: 60,
      maxParticipants: 4,
    });
  } catch (err: any) {
    // createRoom es idempotente en la práctica; se reporta cualquier caso distinto de
    // "already exists".
    if (!String(err?.message || '').toLowerCase().includes('already exists')) {
      return res.status(500).json({ error: `No se pudo crear la sala: ${err.message}` });
    }
  }

  try {
    const at = new AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET, { identity });
    at.addGrant({
      room: roomName,
      roomJoin: true,
      canPublish: true,
      canSubscribe: true,
      canPublishData: true,
    });
    const token = await at.toJwt();
    return res.json({ token, url: LIVEKIT_URL, room: roomName, identity });
  } catch (err: any) {
    return res.status(500).json({ error: `No se pudo generar el token: ${err.message}` });
  }
});

// ----- API: registro de auditoría de cumplimiento -------------------------------------------

app.post('/api/compliance/logs', (req: Request, res: Response) => {
  try {
    const { log } = req.body;
    if (log) {
      const id = `c-log-${Date.now()}`;
      complianceLogs.unshift({ id, timestamp: new Date().toLocaleTimeString(), ...log });
      return res.status(201).json({ status: 'ok', id });
    }
    return res.status(400).json({ error: 'Falta el contenido del log' });
  } catch (err: any) {
    return res.status(500).json({ error: err.message });
  }
});

app.get('/api/compliance/logs', (_req: Request, res: Response) => {
  res.json(complianceLogs);
});

// ----- Vite + servicio de archivos estáticos -----------------------------------------------

async function startServer() {
  const server = http.createServer(app);

  if (process.env.NODE_ENV !== 'production') {
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.join(process.cwd(), 'dist');
    app.use(express.static(distPath));
    app.get('*', (_req: Request, res: Response) => {
      res.sendFile(path.join(distPath, 'index.html'));
    });
  }

  server.listen(PORT, '0.0.0.0', () => {
    console.log(`Portal Apex escuchando en http://0.0.0.0:${PORT}`);
    if (!liveKitConfigured()) {
      console.warn('Faltan las credenciales de LiveKit — /api/livekit/token devolverá 500 hasta que LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET se definan en .env');
    }
  });
}

startServer();
