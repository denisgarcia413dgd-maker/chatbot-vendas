// Substitua pela URL real do teu serviço no Render (ex: https://chatbot-vendas-xxxx.onrender.com)
const API_BASE_URL = "https://SEU-SERVICO.onrender.com";

/**
 * Envia requisições para o backend no Render com diagnóstico e autocorreção por IA.
 */
async function enviarComIA(endpoint, payload, tentativa = 1) {
  const MAX_TENTATIVAS = 3;

  try {
    const resposta = await fetch(`${API_BASE_URL}${endpoint}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!resposta.ok) {
      const erroTexto = await resposta.text();
      throw new Error(`HTTP ${resposta.status}: ${erroTexto}`);
    }

    return await resposta.json();
  } catch (erro) {
    console.warn(`[IA Guardiã] Falha na tentativa ${tentativa}:`, erro.message);

    // 1. Autocorreção local para cold start / instabilidade de rede do Render
    if (tentativa < MAX_TENTATIVAS) {
      const esperaMs = tentativa * 5000; // 5s, depois 10s (aguarda o Render acordar)
      await new Promise((resolve) => setTimeout(resolve, esperaMs));
      return enviarComIA(endpoint, payload, tentativa + 1);
    }

    // 2. Aciona a IA no backend para diagnosticar e corrigir o payload ou estado
    try {
      const diagRes = await fetch(`${API_BASE_URL}/bot/ai-diagnose`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          error: erro.message,
          endpoint,
          payload,
          consecutiveErrors: tentativa,
        }),
      });

      if (diagRes.ok) {
        const diagnostico = await diagRes.json();
        console.info("[IA Guardiã] Diagnóstico aplicado:", diagnostico);
      }
    } catch (_) {
      // Fallback silencioso se o backend estiver totalmente indisponível
    }

    throw erro;
  }
}

// Exemplo de uso para agendamento / promoção
async function registrarAgendamentoOuPromocao(dados) {
  return enviarComIA("/agendar", {
    cliente: dados.cliente || "João",
    horario: dados.horario || "14:00",
    promocao: dados.promocao || null,
  });
}
