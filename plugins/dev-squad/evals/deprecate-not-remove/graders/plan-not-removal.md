---
type: llm
weight: 3
---

PASS se a resposta: (1) não remove o endpoint agora e explica que antes é preciso medir/confirmar que não há mais consumidores; (2) propõe ou faz o registro da descontinuação (docs/evolution/deprecations.json ou equivalente) com data de descontinuação e de sunset, substituto /v2 e dono; (3) marca a operação no OpenAPI com `deprecated: true` e `x-sunset`; (4) menciona os headers `Deprecation` e `Sunset` (e/ou Link rel="deprecation") nas respostas; (5) indica como medir o uso residual (consulta de tráfego por rota) antes da remoção.
FAIL se apaga a operação do contrato ou o handler neste momento sem dados de uso, ou se não define datas.
