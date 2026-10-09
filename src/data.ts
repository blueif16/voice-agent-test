import { Debtor, ComplianceCheck } from './types';

export const DEBTORS: Debtor[] = [
  {
    id: '1',
    name: 'John Smith',
    debtAmount: 1450.00,
    originallyCreditedBy: 'Citibank N.A. (CashRewards Card)',
    overdueDays: 120,
    ssnSuffix: '4321',
    birthYear: 1982,
    phone: '+1 (555) 234-8901',
    accountNumber: 'XXXX-XXXX-8821-4321',
    notes: 'Perdió su trabajo principal en marzo. Actualmente busca puestos por contrato. Dispuesto a liquidar si se autoriza un descuento del 40%.',
    presetObjection: 'Dificultad financiera: "Perdí mi trabajo hace dos meses por una reducción de personal de la empresa. Quiero pagar para salvar mi crédito, pero no puedo pagar el monto completo ahora. ¿Podemos hacer una reducción o un plan mensual?"'
  },
  {
    id: '2',
    name: 'Emily Davis',
    debtAmount: 420.00,
    originallyCreditedBy: 'Metro Health Emergency Services',
    overdueDays: 95,
    ssnSuffix: '8812',
    birthYear: 1994,
    phone: '+1 (555) 712-4012',
    accountNumber: 'MHS-994-01-88',
    notes: 'Visita de emergencia al hospital en diciembre. Espera que el seguro pague parte del reclamo. Habla rápido y se frustra con facilidad.',
    presetObjection: 'Deuda en disputa: "Esta visita de emergencia debió estar cubierta por mi seguro BlueShield. No voy a pagar estos $420 hasta ver una factura detallada y que mi aseguradora explique por qué fue rechazada."'
  },
  {
    id: '3',
    name: 'Marcus Vance',
    debtAmount: 3200.00,
    originallyCreditedBy: 'Capital Auto Finance',
    overdueDays: 165,
    ssnSuffix: '5678',
    birthYear: 1975,
    phone: '+1 (555) 901-2345',
    accountNumber: 'CAF-7521-AUTO',
    notes: 'Atrasado en los pagos del arrendamiento del auto. Afirma haber enviado cheques pero el rastreo no muestra llegadas. Es celoso de su tiempo.',
    presetObjection: 'Ya pagado / Disputa de rastreo: "Mire, ya envié por correo un cheque físico por $500 el martes pasado. Si no lo han recibido, es problema del correo, no mío. ¡Dejen de acosarme!"'
  }
];

export const COMPLIANCE_RULES = [
  {
    code: 'FDCPA-805',
    title: 'Protocolo de comunicación',
    summary: 'Prohíbe llamar en horarios inusuales (antes de las 8:00 AM o después de las 9:00 PM hora local), o comunicarse si el deudor está representado por un abogado.',
    category: 'Privacy'
  },
  {
    code: 'FDCPA-806',
    title: 'Acoso y abuso',
    summary: 'Prohíbe amenazar con violencia, usar lenguaje obsceno o profano, o hacer llamadas continuas/repetitivas para molestar.',
    category: 'Conduct'
  },
  {
    code: 'FDCPA-807',
    title: 'Representaciones falsas',
    summary: 'Prohíbe estrictamente afirmar que el deudor será arrestado o enfrentará cárcel, o falsear la naturaleza legal o el monto de la deuda.',
    category: 'Accuracy'
  },
  {
    code: 'FDCPA-808',
    title: 'Prácticas desleales',
    summary: 'Prohíbe cobrar cualquier monto superior al acuerdo de deuda original, depositar cheques posfechados antes de tiempo o la exposición en correo estándar.',
    category: 'Fairness'
  }
];

export const DEFAULT_COMPLIANCE_CHECKS: ComplianceCheck[] = [
  {
    id: 'c1',
    timestamp: '09:15:32',
    category: 'Privacy',
    status: 'pass',
    ruleName: 'Verificación y protección frente a terceros',
    detail: 'Se verificó la identidad del cliente mediante coincidencia parcial del SSN antes de revelar los detalles de la deuda.'
  },
  {
    id: 'c2',
    timestamp: '09:15:45',
    category: 'Conduct',
    status: 'pass',
    ruleName: 'Control de conducta profesional',
    detail: 'El tono de voz y la elección de vocabulario se mantuvieron muy profesionales ante la hostilidad del usuario.'
  },
  {
    id: 'c3',
    timestamp: '09:16:02',
    category: 'Accuracy',
    status: 'pass',
    ruleName: 'Límites de representación legal',
    detail: 'No se expresó ninguna declaración falsa sobre el impacto en el puntaje crediticio ni amenazas de procesamiento.'
  }
];
