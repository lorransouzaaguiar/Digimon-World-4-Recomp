/**
 * Gravar o que o jogador faz no controle e reproduzir depois, sem ninguem.
 *
 *   DW4_INPUT_RECORD=<arquivo>   grava (jogando normalmente, com janela)
 *   DW4_INPUT_REPLAY=<arquivo>   reproduz (serve sem janela: scripts/soak.py --replay)
 *
 * O que se grava e o relatorio USB pronto do controle (botoes, gatilhos e os
 * dois analogicos com o valor inteiro), no ultimo ponto antes de o jogo ler:
 * teclado, controle e roteiro entram todos. Cada mudanca vira uma linha
 *
 *   <flip> <porta> <36 digitos hex: bytes 2..19 do relatorio>
 *
 * presa ao numero do flip (quadro apresentado desde o boot), como o f<N> do
 * input_script.c: a logica do jogo anda por quadro, entao a reproducao nao
 * depende da velocidade da maquina. Depende, sim, de o jogo levar o mesmo
 * numero de quadros em cada carregamento, e de partir do mesmo save: por
 * isso scripts/record_scenario.sh guarda uma copia do save junto.
 *
 * A ancora ("A <flip>"): os logos e o video de abertura andam pelo relogio,
 * nao por quadro (a primeira gravacao feita com janela chegou ao titulo ~300
 * flips antes da reproducao sem janela, e todo botao caiu na tela errada).
 * Por isso grava-se o flip em que a tela de titulo aparece -- o primeiro
 * quadro com ANCHOR_DRAWS lotes ou mais; logos e video tem 1 ou 2 -- e a
 * reproducao: antes do titulo, ignora a gravacao e da toques de START ate o
 * video ser pulado; do titulo em diante, aplica a gravacao deslocada pela
 * diferenca entre o flip do titulo de agora e o gravado.
 *
 * As leituras ("E <flip> <offset> <tamanho>"): so a ancora do titulo nao
 * bastou. Cada carregamento (menu Entry, o save, uma area) leva um numero de
 * flips diferente a cada execucao, e quem joga aperta o botao 20 a 30 flips
 * depois de a tela aparecer: em duas reproducoes da mesma gravacao, uma
 * perdeu o START do titulo e a outra chegou ao portal da Central Area tarde
 * demais. Grava-se entao toda leitura posicionada que o jogo faz (toolkit,
 * xbox_SetFileReadTap), e na reproducao a mesma leitura -- mesmo offset e
 * tamanho, na mesma ordem de repeticao -- acerta de novo o deslocamento. As
 * leituras em fluxo (video e musica, READ_STREAM_MAX bytes ou menos) andam
 * pelo relogio do som e nao pelo carregamento: ficam gravadas, mas nao
 * acertam nada.
 *
 * Na reproducao, as portas que aparecem no arquivo passam a ser dele (o
 * controle de verdade e ignorado nelas); as outras ficam como estao. Depois
 * da ultima linha vale o ultimo estado gravado.
 *
 * Nada do jogo vai para o arquivo, so a entrada do jogador; ainda assim ele
 * so serve com o save de quem gravou, e fica em tests/local/ (fora do git).
 */

#include <SDL.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "dw4_hooks.h"

/* toolkit, src/usb/usb_gamepad.c e src/kernel/kernel_bridge.c (patch do port,
 * PORT_NOTES.md 4.23) */
void usb_gamepad_set_report_tap(void (*tap)(int pad, uint8_t *report));
void xbox_SetFileReadTap(void (*tap)(uint64_t offset, uint32_t length));

#define PADS 4
#define STATE_BYTES 18                      /* bytes 2..19 do relatorio */

typedef struct {
    uint64_t flip;
    uint8_t state[STATE_BYTES];
} Rec;

static SDL_mutex *s_lock;

/* gravacao */
static FILE *s_out;
static uint8_t s_last[PADS][STATE_BYTES];
static int s_have_last[PADS];

/* reproducao */
static Rec *s_rec[PADS];
static size_t s_n[PADS], s_pos[PADS];
static uint64_t s_last_flip;
static int s_done_said;

/* ancora: a tela de titulo */
#define ANCHOR_DRAWS 50
static int s_mode;                          /* 1 grava, 2 reproduz */
static volatile uint64_t s_anchor;          /* flip do titulo nesta execucao (0 = ainda nao) */
static uint64_t s_rec_anchor;               /* o gravado (0 = gravacao sem ancora) */

/* leituras do jogo */
#define READ_STREAM_MAX 16384
typedef struct {
    uint64_t flip, offset;
    uint32_t length;
    int used;
} Ev;
static Ev *s_ev;
static size_t s_nev, s_ev_from;
static volatile int64_t s_delta;            /* flip de agora - flip da gravacao */

static void read_tap(uint64_t offset, uint32_t length)
{
    uint64_t flip = dw4_frame_count();

    SDL_LockMutex(s_lock);
    if (s_mode == 1) {
        fprintf(s_out, "E %llu %llu %u\n", (unsigned long long)flip,
                (unsigned long long)offset, length);
    } else if (length > READ_STREAM_MAX && s_anchor) {
        /* A proxima ocorrencia ainda nao usada desta leitura, sem voltar no
         * tempo: as leituras de um carregamento saem na mesma ordem. */
        for (size_t i = s_ev_from; i < s_nev; i++) {
            if (s_ev[i].used || s_ev[i].offset != offset || s_ev[i].length != length)
                continue;
            if (s_ev[i].flip >= s_rec_anchor) {
                int64_t d = (int64_t)flip - (int64_t)s_ev[i].flip;

                /* Um salto de mais de 10 s nao e atraso de carregamento: e outra
                 * ocorrencia da mesma leitura, mais adiante na gravacao. */
                if (d - s_delta > 600 || s_delta - d > 600)
                    break;

                if (d - s_delta > 20 || s_delta - d > 20)
                    fprintf(stderr, "[REC] leitura @%llu no flip %llu (gravado: %llu): "
                            "deslocamento %lld -> %lld flips\n", (unsigned long long)offset,
                            (unsigned long long)flip, (unsigned long long)s_ev[i].flip,
                            (long long)s_delta, (long long)d);
                s_delta = d;
            }
            s_ev[i].used = 1;
            while (s_ev_from < s_nev && s_ev[s_ev_from].used)
                s_ev_from++;
            break;
        }
    }
    SDL_UnlockMutex(s_lock);
}

/* O flip no relogio da gravacao (o proprio flip quando nao se reproduz nada):
 * e nele que o passo at:<N> do roteiro espera, para marcar o mesmo momento
 * do jogo em toda reproducao. Antes do titulo, 0. */
uint64_t dw4_input_record_clock(void)
{
    uint64_t flip = dw4_frame_count();
    int64_t t;

    if (s_mode != 2 || !s_rec_anchor)
        return flip;
    if (!s_anchor)
        return 0;
    t = (int64_t)flip - s_delta;
    return t > 0 ? (uint64_t)t : 0;
}

void dw4_input_record_flip(unsigned draws)
{
    if (!s_mode || s_anchor || draws < ANCHOR_DRAWS)
        return;
    SDL_LockMutex(s_lock);
    s_anchor = dw4_frame_count();
    if (s_mode == 1)
        fprintf(s_out, "A %llu\n", (unsigned long long)s_anchor);
    else if (s_rec_anchor) {
        s_delta = (int64_t)s_anchor - (int64_t)s_rec_anchor;
        fprintf(stderr, "[REC] titulo no flip %llu (gravado: %llu): gravacao deslocada em %lld flips\n",
                (unsigned long long)s_anchor, (unsigned long long)s_rec_anchor,
                (long long)s_anchor - (long long)s_rec_anchor);
    }
    SDL_UnlockMutex(s_lock);
}

static void tap_record(int pad, uint8_t *report)
{
    char hex[STATE_BYTES * 2 + 1];

    if (pad < 0 || pad >= PADS)
        return;
    SDL_LockMutex(s_lock);
    if (!s_have_last[pad] || memcmp(s_last[pad], report + 2, STATE_BYTES)) {
        /* O estado em repouso antes de qualquer toque nao precisa de linha. */
        static const uint8_t rest[STATE_BYTES];

        if (s_have_last[pad] || memcmp(rest, report + 2, STATE_BYTES)) {
            for (int i = 0; i < STATE_BYTES; i++)
                snprintf(hex + i * 2, 3, "%02X", report[2 + i]);
            fprintf(s_out, "%llu %d %s\n", (unsigned long long)dw4_frame_count(), pad, hex);
        }
        memcpy(s_last[pad], report + 2, STATE_BYTES);
        s_have_last[pad] = 1;
    }
    SDL_UnlockMutex(s_lock);
}

static void tap_replay(int pad, uint8_t *report)
{
    uint64_t flip;

    if (pad < 0 || pad >= PADS || !s_n[pad])
        return;
    flip = dw4_frame_count();
    SDL_LockMutex(s_lock);
    if (s_rec_anchor) {
        if (!s_anchor) {
            /* Antes do titulo: toques de START (pulam o video; os logos os ignoram). */
            memset(report + 2, 0, STATE_BYTES);
            if (pad == 0 && flip > 120 && flip % 60 < 6)
                report[2] = 0x10;
            SDL_UnlockMutex(s_lock);
            return;
        }
        /* Do titulo em diante: o relogio da gravacao. */
        flip = (uint64_t)((int64_t)flip - s_delta);
    }
    while (s_pos[pad] < s_n[pad] && s_rec[pad][s_pos[pad]].flip <= flip)
        s_pos[pad]++;
    if (s_pos[pad] && s_rec[pad][s_pos[pad] - 1].flip >= s_rec_anchor)
        memcpy(report + 2, s_rec[pad][s_pos[pad] - 1].state, STATE_BYTES);
    else
        memset(report + 2, 0, STATE_BYTES);
    if (!s_done_said && flip > s_last_flip) {
        s_done_said = 1;
        fprintf(stderr, "[REC] reproducao: fim da gravacao no flip %llu\n",
                (unsigned long long)s_last_flip);
    }
    SDL_UnlockMutex(s_lock);
}

static int load(const char *path)
{
    FILE *f = fopen(path, "r");
    char line[256];
    size_t cap[PADS] = { 0 }, total = 0;

    if (!f)
        return 0;
    while (fgets(line, sizeof line, f)) {
        unsigned long long flip;
        int pad;
        char hex[STATE_BYTES * 2 + 1];
        Rec *r;

        if (line[0] == 'A' && sscanf(line + 1, "%llu", &flip) == 1) {
            s_rec_anchor = flip;
            continue;
        }
        if (line[0] == 'E') {
            unsigned long long off;
            unsigned len;

            if (sscanf(line + 1, "%llu %llu %u", &flip, &off, &len) == 3
                    && len > READ_STREAM_MAX) {
                if (s_nev % 4096 == 0) {
                    Ev *grown = realloc(s_ev, (s_nev + 4096) * sizeof *grown);

                    if (!grown)
                        break;
                    s_ev = grown;
                }
                s_ev[s_nev++] = (Ev){ .flip = flip, .offset = off, .length = len };
            }
            continue;
        }
        if (line[0] == '#' || sscanf(line, "%llu %d %36s", &flip, &pad, hex) != 3)
            continue;
        if (pad < 0 || pad >= PADS || strlen(hex) != STATE_BYTES * 2)
            continue;
        if (s_n[pad] == cap[pad]) {
            Rec *grown;

            cap[pad] = cap[pad] ? cap[pad] * 2 : 1024;
            grown = realloc(s_rec[pad], cap[pad] * sizeof *grown);
            if (!grown)
                break;
            s_rec[pad] = grown;
        }
        r = &s_rec[pad][s_n[pad]++];
        r->flip = flip;
        for (int i = 0; i < STATE_BYTES; i++) {
            unsigned v = 0;

            sscanf(hex + i * 2, "%2x", &v);
            r->state[i] = (uint8_t)v;
        }
        if (flip > s_last_flip)
            s_last_flip = flip;
        total++;
    }
    fclose(f);
    return total > 0;
}

void dw4_input_record_init(void)
{
    const char *rec = getenv("DW4_INPUT_RECORD"), *rep = getenv("DW4_INPUT_REPLAY");

    if (rep && *rep) {
        if (!load(rep)) {
            fprintf(stderr, "[REC] DW4_INPUT_REPLAY: nada lido de %s\n", rep);
            return;
        }
        s_lock = SDL_CreateMutex();
        fprintf(stderr, "[REC] reproduzindo %s (%zu+%zu+%zu+%zu mudancas, ate o flip %llu)\n",
                rep, s_n[0], s_n[1], s_n[2], s_n[3], (unsigned long long)s_last_flip);
        s_mode = 2;
        usb_gamepad_set_report_tap(tap_replay);
        if (s_nev)
            xbox_SetFileReadTap(read_tap);
    } else if (rec && *rec) {
        s_out = fopen(rec, "w");
        if (!s_out) {
            fprintf(stderr, "[REC] DW4_INPUT_RECORD: nao abriu %s\n", rec);
            return;
        }
        /* Uma linha por vez no disco: o jogo fecha por atalho, sem aviso. */
        setvbuf(s_out, NULL, _IOLBF, 0);
        fprintf(s_out, "# dw4-input 1: <flip> <porta> <bytes 2..19 do relatorio do controle>\n");
        s_lock = SDL_CreateMutex();
        fprintf(stderr, "[REC] gravando a entrada em %s\n", rec);
        s_mode = 1;
        usb_gamepad_set_report_tap(tap_record);
        xbox_SetFileReadTap(read_tap);
    }
}
