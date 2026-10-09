export interface Debtor {
  id: string;
  name: string;
  debtAmount: number;
  originallyCreditedBy: string;
  overdueDays: number;
  ssnSuffix: string;
  birthYear: number;
  phone: string;
  accountNumber: string;
  notes: string;
  presetObjection: string;
}

export interface Message {
  id: string;
  role: 'user' | 'agent' | 'system';
  text: string;
  timestamp: Date;
  isAudio?: boolean;
  // Verdadero hasta que el productor indica que la intervención es final. Los mensajes
  // pendientes del usuario se muestran como borradores atenuados; los del agente se animan.
  pending?: boolean;
  // Número de secuencia emitido por el servidor; se usa para renderizar en orden de emisión
  // en lugar del orden de llegada de DataReceived.
  seq?: number;
}

export type CallStage =
  | 'idle'
  | 'opening'
  | 'verify'
  | 'explain'
  | 'negotiation'
  | 'compliance'
  | 'commitment'
  | 'summary';

export interface ComplianceCheck {
  id: string;
  timestamp: string;
  category: string;
  status: 'pass' | 'violation' | 'review';
  ruleName: string;
  detail: string;
}

export interface CallStats {
  duration: number;
  interruptionCount: number;
  sentiment: 'positive' | 'neutral' | 'negative' | 'tense';
  complianceScore: number; // 0 - 100
}
