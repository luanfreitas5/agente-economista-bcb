# Arquitetura

## Decisões

| Decisão | Motivo | Custo aceito |
|---|---|---|
| Python calcula, LLM explica | Números auditáveis e testáveis sem LLM | Perguntas sem ferramenta correspondente são recusadas |
| Checagem de lastro dos números | Alucinação numérica é o principal risco; o prompt sozinho não garante | Pode recusar respostas corretas que derivem um número |
| Fontes montadas pelo código | A citação não depende do modelo | Rodapé pode listar fontes consultadas e não citadas |
| Saída estruturada montada pelo código | Modelos locais pequenos falham ao combinar ferramentas e JSON | O texto da resposta é livre |
| Memória em processo (`InMemoryDb`) | Simples e suficiente para demonstração | Perdida ao reiniciar |
| OpenTelemetry | Um só instrumento para JSONL local, Phoenix e Langfuse | Configuração por variáveis `OTEL_*` |
| Cache por URL em bronze | Ingestão idempotente e histórico imutável | Disco cresce; limpeza é manual |
