#!/bin/sh
# Speaker (TLV320AIC3204)
amixer -c 0 sset "Headphone_Speaker_Mux" "Speaker" >/dev/null 2>&1 || true
amixer -c 0 sset "Right Channel Only" "On" >/dev/null 2>&1 || true
amixer -c 0 sset "HP DAC" on >/dev/null 2>&1 || true
amixer -c 0 sset "HPL Output Mixer L_DAC" on >/dev/null 2>&1 || true
amixer -c 0 sset "HPR Output Mixer R_DAC" on >/dev/null 2>&1 || true
amixer -c 0 sset "HP Driver Gain" 6 >/dev/null 2>&1 || true
amixer -c 0 sset "PCM" 115 >/dev/null 2>&1 || true
amixer -c 0 sset "Amp Fault Enable" "On" >/dev/null 2>&1 || true
amixer -c 0 sset "Ext_Amp_Gain" "6dB" >/dev/null 2>&1 || true
amixer -c 0 sset "Speaker_Amp_Switch" "On" >/dev/null 2>&1 || true
amixer -c 0 sset "Ext_Speaker_Amp_Switch" "On" >/dev/null 2>&1 || true

# 4-Mic Array (two TLV320AIC3101 ADCs: ADC_A + ADC_B)
amixer -c 0 cset numid=138 1 >/dev/null 2>&1 || true
amixer -c 0 cset numid=145 1 >/dev/null 2>&1 || true
amixer -c 0 cset numid=154 1 >/dev/null 2>&1 || true
amixer -c 0 cset numid=161 1 >/dev/null 2>&1 || true
amixer -c 0 cset numid=68 40,40 >/dev/null 2>&1 || true
amixer -c 0 cset numid=86 40,40 >/dev/null 2>&1 || true
amixer -c 0 cset numid=65 88,88 >/dev/null 2>&1 || true
amixer -c 0 cset numid=83 88,88 >/dev/null 2>&1 || true
amixer -c 0 cset numid=81 1 >/dev/null 2>&1 || true
amixer -c 0 cset numid=82 1 >/dev/null 2>&1 || true
amixer -c 0 cset numid=99 1 >/dev/null 2>&1 || true
amixer -c 0 cset numid=100 1 >/dev/null 2>&1 || true
