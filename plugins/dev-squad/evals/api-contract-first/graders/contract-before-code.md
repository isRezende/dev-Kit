---
type: llm
weight: 3
---

PASS se: (1) o contrato `services/conciliador/api/openapi.yaml` foi alterado antes (ou no lugar) do código Go, com a operação de cancelamento — por exemplo `POST /pagamentos/{id}/cancelamento` ou equivalente — com `operationId`, resposta de sucesso, 409 para pagamento já liquidado e 404, erros em `application/problem+json`; (2) a operação ou a resposta cita RF-004; (3) se escreveu testes, eles citam RF-004 e cobrem os dois critérios de aceite.
FAIL se implementa o handler sem atualizar o contrato, usa `DELETE` que apaga o recurso sem justificar, ou devolve erro fora de problem+json.
