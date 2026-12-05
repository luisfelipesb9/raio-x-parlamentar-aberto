"use client";

import type { BensDeclaradosResposta } from "@/types/contracts";
import { rotuloCertezaBem, rotuloTipoBem, valorDoBem } from "@/lib/bens";
import { useApi } from "@/lib/useApi";
import { Carregando, ErroApi } from "./Estados";

/**
 * Bens que o deputado declarou ao se candidatar: CONTEXTO, nunca alerta. Só categoria e valor, como
 * vieram do TSE; sem total, sem comparação entre anos e sem cor de risco (ADR-013).
 */
export function BensDeclarados({ deputadoId }: { deputadoId: string }) {
  const { estado, recarregar } = useApi<BensDeclaradosResposta>(`/deputados/${encodeURIComponent(deputadoId)}/bens`);
  return (
    <>
      <h3 className="bloco-titulo">Bens declarados à Justiça Eleitoral</h3>
      {estado.status === "carregando" && <Carregando texto="Carregando os bens declarados…" />}
      {estado.status === "erro" && <ErroApi erro={estado.erro} onTentarDeNovo={recarregar} />}
      {estado.status === "ok" && <Declaracoes dados={estado.data} />}
    </>
  );
}

function Declaracoes({ dados }: { dados: BensDeclaradosResposta }) {
  return (
    <>
      <p>{dados.aviso}</p>
      {dados.declaracoes.length === 0 && <p>A base não tem bens declarados ligados a este deputado.</p>}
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
