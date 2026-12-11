# Vídeo explicativo do dev-squad

`explainer.py` gera um vídeo de cerca de 1m50s (1920x1080, 30 fps, legendas em PT-BR, sem áudio) com o fluxo do kit: princípio, kickoff, matriz de stack, bootstrap, issue até merge, entrega, time e guardrails, e como começar. O vídeo é código: quando o kit mudar, edite a cena e renderize de novo.

## Renderizar
```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install manim                 # Linux: sudo apt install libpango1.0-dev antes
./render.sh                       # gera dev-squad-explainer.mp4 (~1,5 min de render)
./render.sh S06GitHubFlow         # refaz só uma cena; ./render.sh sem argumentos junta tudo
```
Não precisa de LaTeX: números e textos usam as fontes Inter e DejaVu Sans Mono (instale a Inter se ela faltar).

## Cenas
| Classe | Conteúdo |
|---|---|
| `S01Intro` | abertura |
| `S02Problem` | começar pelo problema (NFRs com números) |
| `S03Kickoff` | 6 fases com portões e artefatos |
| `S04StackMatrix` | matriz ponderada e sensibilidade (Go → JVM) |
| `S05Bootstrap` | ADR → `bootstrap_stack.py` → arquivos da stack |
| `S06GitHubFlow` | label → Action com TDD → PR com checks → `@claude` → merge |
| `S07Delivery` | release, scan, SBOM, assinatura, staging, produção, rollback |
| `S08TeamGuardrails` | 8 papéis e guardrails |
| `S09Start` | três comandos e onde está o guia |

Estilo: as cores seguem as zonas (roxo = sua máquina, verde-água = GitHub, cinza = entrega, âmbar = decisão humana). Use `fit()` para que nenhum texto passe da área útil, e confira quadros com `manim -ql` antes da renderização final.
