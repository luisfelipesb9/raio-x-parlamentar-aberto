"use client";

import type { BensDeclaradosResposta } from "@/types/contracts";
import { TEXTO_SEM_BENS, rotuloCertezaBem, rotuloTipoBem, situacaoBens, valorDoBem } from "@/lib/bens";
import { useApi } from "@/lib/useApi";

/**
 * Bens que o deputado declarou ao se candidatar: CONTEXTO, nunca alerta. Só categoria e valor, como
 * vieram do TSE; sem total, sem comparação entre anos e sem cor de risco (ADR-013).
 */
export function BensDeclarados({ deputadoId }: { deputadoId: string }) {
  const { estado } = useApi<BensDeclaradosResposta>(`/deputados/${encodeURIComponent(deputadoId)}/bens`);
  // Contexto opcional: enquanto carrega, se falhar ou se a base não tem bens ingeridos, o bloco não aparece.
  if (estado.status !== "ok" || situacaoBens(estado.data) === "oculto") return null;
  return (
    <>
      <h3 className="bloco-titulo">Bens declarados à Justiça Eleitoral</h3>
      <Declaracoes dados={estado.data} />
    </>
  );
}

function Declaracoes({ dados }: { dados: BensDeclaradosResposta }) {
  return (
    <>
      <p>{dados.aviso}</p>
      {situacaoBens(dados) === "sem_bens" && <p>{TEXTO_SEM_BENS}</p>}
      {dados.declaracoes.map((d) => (
        <section key={d.ano} aria-label={`Declaração de ${d.ano}`}>
          <h4>Declaração de {d.ano}</h4>
          <ul className="fontes-lista">
            {d.itens.map((b, i) => (
              <li key={`${b.ordem ?? "s"}-${i}`}>
                <span>{rotuloTipoBem(b.tipo)}</span>
                <span className="fonte-data">{valorDoBem(b.valor)}</span>
              </li>
            ))}
          </ul>
          <p className="evid-meta">
            {rotuloCertezaBem(d.nivel)}. Fonte: arquivo oficial de bens de candidatos do TSE{d.url_fonte ? <> (<a href={d.url_fonte}>baixar</a>)</> : null}. Para
            conferir a declaração original, busque o candidato de número sequencial {d.sq_candidato} no <a href={d.url_consulta}>DivulgaCandContas</a>.
          </p>
        </section>
      ))}
    </>
  );
}
