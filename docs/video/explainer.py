"""Vídeo explicativo do dev-squad (Manim Community).

Renderização: ./render.sh  (gera dev-squad-explainer.mp4)
Uma classe por cena; render.sh renderiza cada uma e concatena sem reencodar.
Para alterar uma cena, edite a classe e rode ./render.sh <NomeDaCena>.
"""

from __future__ import annotations

from itertools import pairwise
from typing import ClassVar

from manim import (
    BOLD,
    DOWN,
    LEFT,
    RIGHT,
    UP,
    Arrow,
    Create,
    FadeIn,
    FadeOut,
    GrowArrow,
    Indicate,
    LaggedStart,
    Line,
    RoundedRectangle,
    Scene,
    Square,
    Text,
    Transform,
    ValueTracker,
    VGroup,
    Write,
    always_redraw,
    config,
)

config.background_color = "#0E1116"

BG = "#0E1116"
TEXT = "#E6E8EB"
MUTED = "#8B949E"
PURPLE = "#8B7CF6"
TEAL = "#2DD4BF"
GRAY = "#9CA3AF"
AMBER = "#F5B642"
RED = "#F87171"
GREEN = "#4ADE80"

FONT = "Inter"
MONO = "DejaVu Sans Mono"
ICON = "DejaVu Sans"


SAFE_W = 13.2


def fit(mob, max_w: float = SAFE_W):
    """Reduz o objeto se passar da largura útil do quadro."""
    if mob.width > max_w:
        mob.scale_to_fit_width(max_w)
    return mob


def txt(s: str, size: float = 28, color: str = TEXT, bold: bool = False, font: str = FONT) -> Text:
    return Text(s, font=font, font_size=size, color=color, weight=BOLD if bold else "NORMAL")


def mono(s: str, size: float = 22, color: str = TEXT) -> Text:
    return Text(s, font=MONO, font_size=size, color=color)


def icon(s: str, size: float = 30, color: str = GREEN) -> Text:
    return Text(s, font=ICON, font_size=size, color=color)


def card(
    title: str, sub: str | None, color: str, w: float = 2.6, h: float = 1.15, size: float = 26
) -> VGroup:
    box = RoundedRectangle(
        corner_radius=0.14, width=w, height=h, stroke_color=color, stroke_width=2,
        fill_color=color, fill_opacity=0.12,
    )  # fmt: skip
    t = fit(txt(title, size, TEXT, bold=True), w - 0.3)
    group = [t]
    if sub:
        s = fit(txt(sub, size * 0.72, MUTED), w - 0.3)
        VGroup(t, s).arrange(DOWN, buff=0.12)
        group.append(s)
    VGroup(*group).move_to(box)
    return VGroup(box, *group)


def chip(label: str, color: str, size: float = 20) -> VGroup:
    t = txt(label, size, color, bold=True)
    box = RoundedRectangle(
        corner_radius=0.12, width=t.width + 0.4, height=t.height + 0.22,
        stroke_color=color, stroke_width=1.5, fill_color=color, fill_opacity=0.15,
    )  # fmt: skip
    t.move_to(box)
    return VGroup(box, t)


class Counter:
    """Número animável em texto puro (sem LaTeX), com vírgula decimal."""

    def __init__(self, pos, size: float = 34, color: str = TEXT) -> None:
        self.tracker = ValueTracker(0.0)
        self.color = color
        self.mob = always_redraw(
            lambda: txt(
                f"{self.tracker.get_value():.2f}".replace(".", ","), size, self.color, bold=True
            ).move_to(pos)
        )


def arrow(a, b, color: str = MUTED, buff: float = 0.12) -> Arrow:
    return Arrow(
        a.get_right(), b.get_left(), buff=buff, color=color, stroke_width=3,
        max_tip_length_to_length_ratio=0.18, tip_length=0.18,
    )  # fmt: skip


class Base(Scene):
    """Cabeçalho de seção + legenda inferior gerenciada."""

    zone: tuple[str, str] | None = None
    title: str = ""

    def setup(self) -> None:
        self._cap: Text | None = None
        self.header = VGroup()
        if self.zone:
            z = chip(self.zone[0], self.zone[1])
            h = txt(self.title, 34, TEXT, bold=True)
            self.header = fit(VGroup(z, h).arrange(RIGHT, buff=0.35)).to_corner(UP + LEFT, buff=0.5)

    def show_header(self) -> None:
        if self.zone:
            self.play(FadeIn(self.header, shift=DOWN * 0.15), run_time=0.6)

    def caption(self, s: str, wait: float = 0.0) -> None:
        new = fit(txt(s, 30, TEXT)).to_edge(DOWN, buff=0.45)
        if self._cap is None:
            self.play(FadeIn(new, shift=UP * 0.1), run_time=0.5)
        else:
            self.play(FadeOut(self._cap, shift=UP * 0.1), FadeIn(new, shift=UP * 0.1), run_time=0.5)
        self._cap = new
        if wait:
            self.wait(wait)

    def clear_all(self, run_time: float = 0.6) -> None:
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=run_time)


# ----------------------------------------------------------------------------- 1
class S01Intro(Base):
    def construct(self) -> None:
        name = txt("dev-squad", 96, TEXT, bold=True)
        sub = txt("um time de engenharia dentro do Claude Code", 36, MUTED)
        chips = VGroup(chip("decide", PURPLE, 26), chip("constrói", TEAL, 26), chip("entrega", GRAY, 26))
        chips.arrange(RIGHT, buff=0.4)
        VGroup(name, sub, chips).arrange(DOWN, buff=0.45)
        self.play(Write(name), run_time=1.2)
        self.play(FadeIn(sub, shift=UP * 0.2), run_time=0.8)
        self.play(LaggedStart(*[FadeIn(c, scale=0.9) for c in chips], lag_ratio=0.25), run_time=1.2)
        self.wait(2.2)
        self.clear_all()


# ----------------------------------------------------------------------------- 2
class S02Problem(Base):
    zone = ("Princípio", AMBER)
    title = "Comece pelo problema, não pela linguagem"

    def construct(self) -> None:
        self.show_header()
        wrong = card("“Vamos fazer em Java”", "decisão por hábito", RED, 4.6, 1.5, 30).shift(
            LEFT * 3.6 + UP * 0.6
        )
        cross = Line(wrong.get_corner(UP + LEFT), wrong.get_corner(DOWN + RIGHT), color=RED, stroke_width=5)
        self.play(FadeIn(wrong), run_time=0.7)
        self.caption("Escolher a stack antes de entender o problema custa caro depois.")
        self.play(Create(cross), run_time=0.6)
        self.wait(1.0)

        items = [
            ("Volume", "2.000 TPS no pico"),
            ("Latência", "p99 < 150 ms"),
            ("Compliance", "PCI-DSS · LGPD"),
            ("Time", "2 devs Java · 2 Python"),
            ("Prazo", "MVP em 8 semanas"),
        ]
        rows = VGroup(
            *[
                VGroup(txt(k, 26, MUTED), txt(v, 28, TEXT, bold=True)).arrange(RIGHT, buff=0.35)
                for k, v in items
            ]
        ).arrange(DOWN, buff=0.28, aligned_edge=LEFT)
        frame = RoundedRectangle(
            corner_radius=0.16, width=rows.width + 0.9, height=rows.height + 0.8,
            stroke_color=TEAL, stroke_width=2, fill_color=TEAL, fill_opacity=0.08,
        )  # fmt: skip
        frame.shift(RIGHT * 3.1 + UP * 0.35)
        rows.move_to(frame)
        self.caption("O dev-squad começa levantando requisitos com números.")
        self.play(FadeIn(frame), run_time=0.5)
        self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.2) for r in rows], lag_ratio=0.3), run_time=2.2)
        self.wait(1.2)
        self.caption("São esses números que vão escolher a stack.", wait=2.2)
        self.clear_all()


# ----------------------------------------------------------------------------- 3
class S03Kickoff(Base):
    zone = ("Sua máquina", PURPLE)
    title = "/dev-squad:kickoff: seis fases com portões"

    def construct(self) -> None:
        self.show_header()
        phases = [
            ("Intake", "produto"),
            ("Stack", "arquiteto"),
            ("Arquitetura", "arquiteto + dados"),
            ("Ameaças", "AppSec"),
            ("Bootstrap", "skill"),
            ("Roadmap", "tech lead + QA"),
        ]
        nodes = VGroup(*[card(p, a, PURPLE, 1.95, 1.25, 22) for p, a in phases]).arrange(RIGHT, buff=0.32)
        nodes.move_to(UP * 0.55)
        gates = VGroup()
        for a, b in pairwise(nodes):
            g = Square(0.2, color=AMBER, fill_color=AMBER, fill_opacity=0.9).rotate(0.785398)
            g.move_to((a.get_right() + b.get_left()) / 2)
            gates.add(g)
        legend = (
            VGroup(
                Square(0.16, color=AMBER, fill_color=AMBER, fill_opacity=0.9).rotate(0.785398),
                txt("portão: você aprova antes de seguir", 22, MUTED),
            )
            .arrange(RIGHT, buff=0.2)
            .next_to(nodes, DOWN, buff=0.7)
        )
        artifacts = [
            "brief.md", "ADR 0001", "overview.md", "threat-model.md", "stack.json", "backlog.json",
        ]  # fmt: skip
        arts = VGroup(
            *[mono(a, 17, MUTED).next_to(n, UP, buff=0.22) for a, n in zip(artifacts, nodes, strict=True)]
        )

        self.caption("Você descreve a ideia; o time conduz o projeto em fases.")
        self.play(LaggedStart(*[FadeIn(n, shift=UP * 0.15) for n in nodes], lag_ratio=0.15), run_time=2.0)
        self.play(
            LaggedStart(*[FadeIn(g, scale=0.5) for g in gates], lag_ratio=0.1), FadeIn(legend), run_time=1.0
        )
        self.caption("Cada fase é feita pelo agente do papel e gera um artefato.")
        for i, node in enumerate(nodes):
            box = node[0]
            self.play(
                box.animate.set_fill(PURPLE, opacity=0.45),
                FadeIn(arts[i], shift=DOWN * 0.1),
                run_time=0.45,
            )
            if i < len(gates):
                self.play(Indicate(gates[i], color=AMBER, scale_factor=1.6), run_time=0.45)
        self.caption("Se você parar no meio, o kickoff retoma de onde parou.", wait=2.5)
        self.clear_all()


# ----------------------------------------------------------------------------- 4
class S04StackMatrix(Base):
    zone = ("Sua máquina", PURPLE)
    title = "/dev-squad:stack-advisor: matriz ponderada"

    CRIT: ClassVar[list[str]] = [
        "Throughput",
        "Custo de execução",
        "Competência do time",
        "Time-to-market",
        "Segurança",
    ]
    STACKS: ClassVar[list[str]] = ["Go", "JVM", "Rust", "Node"]
    SCORES: ClassVar[dict[str, list[int]]] = {
        "Go": [5, 5, 3, 4, 5],
        "JVM": [4, 3, 5, 4, 4],
        "Rust": [5, 5, 2, 2, 5],
        "Node": [3, 3, 3, 4, 3],
    }
    W1: ClassVar[list[int]] = [25, 15, 20, 20, 20]
    W2: ClassVar[list[int]] = [15, 5, 40, 20, 20]

    def total(self, stack: str, weights: list[int]) -> float:
        return sum(s * w for s, w in zip(self.SCORES[stack], weights, strict=True)) / 100

    def construct(self) -> None:
        self.show_header()
        col_x = [-4.6, -1.55, 0.35, 2.0, 3.65, 5.3]
        top = 2.0
        dy = 0.62
        heads = VGroup(txt("Critério", 22, MUTED).move_to([col_x[0], top, 0]))
        heads.add(txt("Peso", 22, MUTED).move_to([col_x[1], top, 0]))
        for i, s in enumerate(self.STACKS):
            heads.add(txt(s, 26, TEXT, bold=True).move_to([col_x[i + 2], top, 0]))
        rule = Line([-6.3, top - 0.32, 0], [6.1, top - 0.32, 0], color="#30363D", stroke_width=1.5)

        crit = VGroup()
        weights = VGroup()
        cells = {s: VGroup() for s in self.STACKS}
        for r, c in enumerate(self.CRIT):
            y = top - dy * (r + 1)
            crit.add(txt(c, 22, TEXT).move_to([col_x[0], y, 0]))
            weights.add(txt(str(self.W1[r]), 22, AMBER).move_to([col_x[1], y, 0]))
            for i, s in enumerate(self.STACKS):
                cells[s].add(txt(str(self.SCORES[s][r]), 24, TEXT).move_to([col_x[i + 2], y, 0]))
        y_tot = top - dy * (len(self.CRIT) + 1) - 0.15
        rule2 = Line([-6.3, y_tot + 0.36, 0], [6.1, y_tot + 0.36, 0], color="#30363D", stroke_width=1.5)
        tot_label = txt("Total ponderado", 22, MUTED).move_to([col_x[0], y_tot, 0])
        totals = {s: Counter([col_x[i + 2], y_tot, 0]) for i, s in enumerate(self.STACKS)}

        self.caption("Os pesos vêm do brief: cada um cita o requisito que o justifica.")
        self.play(FadeIn(heads), Create(rule), run_time=0.7)
        self.play(
            LaggedStart(*[FadeIn(VGroup(c, w)) for c, w in zip(crit, weights, strict=True)], lag_ratio=0.15),
            run_time=1.4,
        )
        self.play(
            LaggedStart(*[FadeIn(cells[s], shift=DOWN * 0.1) for s in self.STACKS], lag_ratio=0.2),
            run_time=1.6,
        )
        self.play(Create(rule2), FadeIn(tot_label), run_time=0.5)
        self.add(*[t.mob for t in totals.values()])
        self.play(
            *[totals[s].tracker.animate.set_value(self.total(s, self.W1)) for s in self.STACKS], run_time=1.6
        )
        hl = RoundedRectangle(
            corner_radius=0.12, width=1.3, height=dy * 6 + 0.75, stroke_color=TEAL, stroke_width=3
        ).move_to([col_x[2], (top + y_tot) / 2, 0])
        totals["Go"].color = TEAL
        self.play(Create(hl), run_time=0.7)
        self.caption("Go vence: concorrência barata e baixo custo por request.", wait=1.8)

        self.caption("Sensibilidade: e se o time não ganhar fluência em Go a tempo?")
        new_w = VGroup(
            *[txt(str(self.W2[r]), 22, AMBER).move_to(weights[r]) for r in range(len(self.CRIT))]
        )  # fmt: skip
        self.play(Transform(weights, new_w), Indicate(crit[2], color=AMBER), run_time=1.0)
        totals["Go"].color = TEXT
        self.play(
            *[totals[s].tracker.animate.set_value(self.total(s, self.W2)) for s in self.STACKS], run_time=1.6
        )
        totals["JVM"].color = TEAL
        self.play(hl.animate.move_to([col_x[3], (top + y_tot) / 2, 0]))
        self.caption("Com mais peso no time, a JVM vence. Tudo isso vai para o ADR.", wait=2.6)
        self.clear_all()


# ----------------------------------------------------------------------------- 5
class S05Bootstrap(Base):
    zone = ("Sua máquina", PURPLE)
    title = "/dev-squad:bootstrap-stack: só a stack escolhida"

    def construct(self) -> None:
        self.show_header()
        adr = card("ADR 0001", "Go + PostgreSQL · aceito", PURPLE, 3.2, 1.3, 26).move_to([-5.0, 1.55, 0])
        cmd = mono("$ bootstrap_stack.py --stack go@services/conciliador", 18, TEXT)
        cmd_box = RoundedRectangle(
            corner_radius=0.12, width=cmd.width + 0.6, height=0.8, stroke_color="#30363D", stroke_width=1.5,
            fill_color="#161B22", fill_opacity=1,
        )  # fmt: skip
        cmd_box.move_to([-3.0 + cmd_box.width / 2, 1.55, 0])
        cmd.move_to(cmd_box)
        self.play(FadeIn(adr), run_time=0.6)
        self.caption("Só depois da decisão a stack é ativada, a partir do ADR.")
        self.play(GrowArrow(arrow(adr, cmd_box)), FadeIn(cmd_box), run_time=0.6)
        self.play(Write(cmd), run_time=1.5)

        files = [
            (".claude/stack.json", "comandos e caminho da stack"),
            (".claude/stacks/go.md", "regras de código Go"),
            (".golangci.yml", "lint com gosec"),
            ("Dockerfile", "distroless, não-root"),
            ("ci-go-services-conciliador.yml", "build, race, govulncheck"),
            ("security.yml · dependabot.yml", "segredos, SAST, atualizações"),
            ("gopls-lsp", "language server no projeto"),
        ]
        rows = VGroup()
        for path, desc in files:
            row = VGroup(icon("✓", 24, GREEN), mono(path, 18, TEXT), txt(desc, 19, MUTED)).arrange(
                RIGHT, buff=0.28
            )
            rows.add(row)
        rows.arrange(DOWN, buff=0.2, aligned_edge=LEFT).next_to(cmd_box, DOWN, buff=0.45).align_to(
            cmd_box, LEFT
        )
        fit(rows, 6.6 - rows.get_left()[0])
        rows.align_to(cmd_box, LEFT)
        self.caption("Regras, lint, CI, Dockerfile e LSP só da stack escolhida.")
        self.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.2) for r in rows], lag_ratio=0.18), run_time=2.6)
        verdict = (
            VGroup(
                mono("go build       ✓", 18, GREEN),
                mono("go test -race  ✓", 18, GREEN),
                mono("golangci-lint  ✓", 18, GREEN),
            )
            .arrange(DOWN, buff=0.18, aligned_edge=LEFT)
            .next_to(adr, DOWN, buff=0.6)
            .align_to(adr, LEFT)
        )
        self.play(FadeIn(verdict), run_time=0.6)
        self.caption("O esqueleto já nasce verde, e o contexto carrega só as regras de Go.", wait=2.4)
        self.clear_all()


# ----------------------------------------------------------------------------- 6
class S06GitHubFlow(Base):
    zone = ("GitHub", TEAL)
    title = "Da issue ao merge: o agente faz, você decide"

    def construct(self) -> None:
        self.show_header()
        issue = card("Issue #4", "Webhook com HMAC", TEAL, 2.5, 1.2, 24)
        action = card("Action", "branch + TDD", TEAL, 2.5, 1.2, 24)
        pr = card("PR #12", "Closes #4", TEAL, 2.5, 1.2, 24)
        you = card("Você", "aprova e faz merge", AMBER, 2.5, 1.2, 24)
        VGroup(issue, action, pr, you).arrange(RIGHT, buff=1.05).shift(UP * 1.3)
        a1, a2, a3 = arrow(issue, action), arrow(action, pr), arrow(pr, you)

        self.caption("O roadmap vira issues com critérios de aceite (sync-github).")
        self.play(FadeIn(issue, shift=UP * 0.15), run_time=0.6)
        self.wait(1.2)
        label = chip("squad:implement", PURPLE, 18).next_to(issue, UP, buff=0.25)
        self.caption("Você lê a issue e aplica a label: isso libera o agente.")
        self.play(FadeIn(label, shift=DOWN * 0.3), run_time=0.6)
        self.play(GrowArrow(a1), FadeIn(action), run_time=0.7)

        tdd = (
            VGroup(
                mono("hmac_invalido  ✗", 17, RED),
                mono("replay_antigo  ✗", 17, RED),
            )
            .arrange(DOWN, buff=0.12, aligned_edge=LEFT)
            .next_to(action, DOWN, buff=0.35)
        )
        self.caption("Testes primeiro: falham, ele implementa, passam.")
        self.play(FadeIn(tdd), run_time=0.6)
        green = (
            VGroup(
                mono("hmac_invalido  ✓", 17, GREEN),
                mono("replay_antigo  ✓", 17, GREEN),
            )
            .arrange(DOWN, buff=0.12, aligned_edge=LEFT)
            .move_to(tdd)
        )
        self.play(Transform(tdd, green), run_time=0.8)
        note = VGroup(txt("sem credencial", 18, MUTED), txt("de push", 18, MUTED)).arrange(DOWN, buff=0.06)
        note.next_to(tdd, DOWN, buff=0.25)
        self.play(FadeIn(note), run_time=0.4)
        self.play(GrowArrow(a2), FadeIn(pr), run_time=0.7)

        checks = [
            ("ci / go", True),
            ("security / secrets", True),
            ("security / sast", True),
            ("pr-title", True),
            ("squad-review", False),
        ]
        rows = (
            VGroup(
                *[
                    VGroup(icon("✓" if ok else "✗", 22, GREEN if ok else RED), mono(name, 18, TEXT)).arrange(
                        RIGHT, buff=0.2
                    )
                    for name, ok in checks
                ]
            )
            .arrange(DOWN, buff=0.12, aligned_edge=LEFT)
            .next_to(pr, DOWN, buff=0.35)
        )
        self.caption("No PR: CI, segurança e a revisão do time como checks obrigatórios.")
        self.play(LaggedStart(*[FadeIn(r) for r in rows], lag_ratio=0.15), run_time=1.4)
        finding = txt("Bloqueante: HMAC não constant-time", 19, RED).next_to(rows, DOWN, buff=0.2)
        self.play(FadeIn(finding), Indicate(rows[-1], color=RED), run_time=0.8)
        self.wait(0.6)

        comment = chip("@claude corrija o bloqueante", AMBER, 18).next_to(finding, DOWN, buff=0.25)
        self.caption("Um comentário no PR e o agente corrige na mesma branch.")
        self.play(FadeIn(comment, shift=UP * 0.15), run_time=0.6)
        fixed = VGroup(icon("✓", 22, GREEN), mono("squad-review", 18, TEXT)).arrange(RIGHT, buff=0.2)
        fixed.move_to(rows[-1], aligned_edge=LEFT)
        self.play(Transform(rows[-1], fixed), FadeOut(finding), run_time=0.8)
        self.play(GrowArrow(a3), FadeIn(you), run_time=0.7)
        merged = chip("merge · squash", GREEN, 20).next_to(you, DOWN, buff=0.35)
        self.caption("Merge só com checks verdes e a sua aprovação do último push.")
        self.play(FadeIn(merged, scale=0.9), run_time=0.6)
        self.wait(2.4)
        self.clear_all()


# ----------------------------------------------------------------------------- 7
class S07Delivery(Base):
    zone = ("Entrega", GRAY)
    title = "Release, imagem verificada e deploy aprovado"

    def construct(self) -> None:
        self.show_header()
        steps = [
            ("Release", "versão e changelog"),
            ("Build", "imagem por stack"),
            ("Trivy", "falha em HIGH"),
            ("SBOM", "CycloneDX"),
            ("Assinatura", "cosign keyless"),
        ]
        top = (
            VGroup(*[card(t, s, GRAY, 2.3, 1.15, 22) for t, s in steps])
            .arrange(RIGHT, buff=0.32)
            .shift(UP * 1.2)
        )
        arrows_top = VGroup(*[arrow(a, b) for a, b in pairwise(top)])
        self.caption("Cada merge gera uma imagem imutável, escaneada e assinada.")
        for i, node in enumerate(top):
            anims = [FadeIn(node, shift=UP * 0.1)]
            if i:
                anims.append(GrowArrow(arrows_top[i - 1]))
            self.play(*anims, run_time=0.5)

        staging = card("Staging", "deploy automático", TEAL, 2.9, 1.2, 24)
        prod = card("Produção", "aguardando você", AMBER, 2.9, 1.2, 24)
        bottom = VGroup(staging, prod).arrange(RIGHT, buff=1.6).shift(DOWN * 0.85)
        down = Arrow(
            top[-1].get_bottom(), staging.get_top() + RIGHT * 0.4, buff=0.15, color=MUTED, stroke_width=3,
            tip_length=0.18,
        )  # fmt: skip
        self.play(GrowArrow(down), FadeIn(staging), run_time=0.7)
        ok = icon("✓", 34, GREEN).next_to(staging, RIGHT, buff=0.15)
        self.play(FadeIn(ok), run_time=0.3)
        self.caption("Ao fazer merge do PR de release, a produção espera a sua aprovação.")
        self.play(GrowArrow(arrow(staging, prod, buff=0.55)), FadeIn(prod), run_time=0.7)
        self.play(Indicate(prod, color=AMBER), run_time=0.9)
        live = card("Produção", "no ar · v0.3.0", GREEN, 2.9, 1.2, 24).move_to(prod)
        self.play(Transform(prod, live), run_time=0.8)
        self.wait(0.6)

        rb = (
            VGroup(
                icon("↺", 30, RED),
                txt("rollout ou smoke test falhou → rollout undo automático", 22, MUTED),
            )
            .arrange(RIGHT, buff=0.25)
            .next_to(bottom, DOWN, buff=0.6)
        )
        self.caption("Se algo falhar no deploy, o pipeline reverte sozinho.")
        self.play(FadeIn(rb, shift=UP * 0.1), run_time=0.6)
        self.wait(2.4)
        self.clear_all()


# ----------------------------------------------------------------------------- 8
class S08TeamGuardrails(Base):
    zone = ("Sempre ativo", PURPLE)
    title = "Oito papéis e guardrails em toda sessão"

    def construct(self) -> None:
        self.show_header()
        roles = [
            ("Produto", "requisitos"), ("Arquiteto", "solução"), ("Tech lead", "plano e revisão"),
            ("Engenharia", "TDD"), ("QA", "testes e carga"), ("AppSec", "ameaças"),
            ("SRE", "entrega e SLO"), ("Dados", "modelo e migrações"),
        ]  # fmt: skip
        grid = VGroup(*[card(r, d, PURPLE, 2.05, 1.05, 21) for r, d in roles])
        grid.arrange_in_grid(rows=4, cols=2, buff=(0.25, 0.22)).shift(LEFT * 3.6 + DOWN * 0.25)
        self.caption("Cada agente cuida de um papel; os independentes trabalham em paralelo.")
        self.play(LaggedStart(*[FadeIn(c, scale=0.92) for c in grid], lag_ratio=0.1), run_time=2.0)

        guards = [
            ("Bloqueia", "rm -rf /, curl | sh, force push"),
            ("Protege", ".env, chaves e migrations aplicadas"),
            ("Escaneia", "segredos a cada arquivo escrito"),
            ("Formata", "lint por linguagem, só o instalado"),
            ("Limita", "agente no CI sem push, sem curl"),
        ]
        rows = (
            VGroup(
                *[
                    VGroup(icon("◆", 20, AMBER), txt(k, 24, TEXT, bold=True), txt(v, 22, MUTED)).arrange(
                        RIGHT, buff=0.25
                    )
                    for k, v in guards
                ]
            )
            .arrange(DOWN, buff=0.32, aligned_edge=LEFT)
            .shift(RIGHT * 2.6 + DOWN * 0.25)
        )
        self.caption("Hooks e permissões barram o que é perigoso antes de acontecer.")
        self.play(LaggedStart(*[FadeIn(r, shift=LEFT * 0.2) for r in rows], lag_ratio=0.2), run_time=2.2)
        self.wait(2.6)
        self.clear_all()


# ----------------------------------------------------------------------------- 9
class S09Start(Base):
    zone = ("Como começar", TEAL)
    title = "Três comandos"

    def construct(self) -> None:
        self.show_header()
        cmds = [
            ("1", "./install.sh", "plugin, agentes e guardrails"),
            ("2", "/dev-squad:kickoff <sua ideia>", "do problema ao roadmap"),
            ("3", "/dev-squad:setup-github <url do kit>", "pipeline, issues e deploy"),
        ]
        rows = VGroup()
        box_w = max(mono(c, 24).width for _, c, _ in cmds) + 0.7
        for n, c, d in cmds:
            num = txt(n, 40, TEAL, bold=True)
            box = RoundedRectangle(
                corner_radius=0.12, width=box_w, height=0.85, stroke_color="#30363D", stroke_width=1.5,
                fill_color="#161B22", fill_opacity=1,
            )  # fmt: skip
            code = mono(c, 24, TEXT).move_to(box).align_to(box, LEFT).shift(RIGHT * 0.35)
            desc = txt(d, 22, MUTED)
            rows.add(VGroup(num, VGroup(box, code), desc).arrange(RIGHT, buff=0.4))
        fit(rows.arrange(DOWN, buff=0.45, aligned_edge=LEFT)).move_to(UP * 0.35)
        self.play(LaggedStart(*[FadeIn(r, shift=UP * 0.15) for r in rows], lag_ratio=0.35), run_time=2.4)
        guide = txt("Passo a passo completo: docs/GUIA.md", 28, TEXT, bold=True).next_to(rows, DOWN, buff=0.7)
        self.caption("Comece por um projeto pequeno e real: o roteiro está em docs/PILOT.md.")
        self.play(FadeIn(guide), run_time=0.6)
        self.wait(3.0)
        end = txt("dev-squad", 72, TEXT, bold=True)
        self.play(*[FadeOut(m) for m in self.mobjects], run_time=0.8)
        self.play(FadeIn(end, scale=0.95), run_time=0.8)
        self.wait(1.5)
        self.play(FadeOut(end), run_time=0.8)


SCENES = [
    S01Intro, S02Problem, S03Kickoff, S04StackMatrix, S05Bootstrap,
    S06GitHubFlow, S07Delivery, S08TeamGuardrails, S09Start,
]  # fmt: skip
__all__ = [s.__name__ for s in SCENES]
