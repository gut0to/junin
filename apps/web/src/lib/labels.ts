export const KIND_LABEL: Record<string, string> = {
  collection: "Cobrança",
  request: "Solicitação",
  promise: "Promessa",
  deadline: "Prazo",
  meeting: "Reunião",
  confirmation: "Confirmação",
  cancellation: "Cancelamento",
  resolution: "Possível resolução",
  follow_up: "Acompanhamento",
  casual: "Casual",
  other: "Outro",
};

export const ACTOR_LABEL: Record<string, string> = { owner: "Você", contact: "Contato", unknown: "A definir" };

export const OBLIGATION_STATUS: Record<string, string> = {
  proposed: "Sugerida",
  open: "Aberta",
  waiting: "Aguardando",
  resolution_suggested: "Resolução sugerida",
  resolved: "Resolvida",
  dismissed: "Descartada",
};

export const ALERT_STATE: Record<string, string> = {
  unread: "Não lido",
  read: "Lido",
  snoozed: "Adiado",
  resolved: "Resolvido",
  archived: "Arquivado",
};

export const PRIORITY_LABEL: Record<string, string> = { low: "Baixa", normal: "Normal", high: "Alta", urgent: "Urgente" };

export const ENGINE_LABEL: Record<string, string> = { rules: "regras", provider: "IA", llm: "IA", manual: "manual" };
