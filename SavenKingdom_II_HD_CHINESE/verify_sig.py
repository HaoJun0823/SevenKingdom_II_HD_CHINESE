#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线交叉验证：把插件的「通配符字节签名」逐一在真实 EXE 上跑一遍。

不加载游戏，只把 PE 映射成虚拟映像（基址 0x400000），用与 core.cpp
ParseHexPat 完全相同的规则（'?' = 一个通配字节，两位十六进制 = 精确字节）
搜索，确认每个签名命中数，并对数据全局读回 imm32 校验目标地址合理。

用法：python verify_sig.py <exe路径> [exe路径...]
"""
import sys
import struct

BASE = 0x400000

def parse_hex_pat(s):
    """返回 (pat, msk)。msk[i]=0xFF 精确，0x00 通配。规则同 core.cpp ParseHexPat。"""
    pat, msk = [], []
    hi = -1
    toks = s.split()
    for tok in toks:
        if tok == '?' or tok == '??' or tok == '*':
            if hi >= 0:
                raise ValueError("半字节通配不接受: " + s)
            pat.append(0); msk.append(0); continue
        if len(tok) == 1:
            v = int(tok, 16)
            pat.append(v); msk.append(0xFF); continue
        if len(tok) == 2:
            v = int(tok, 16)
            pat.append(v); msk.append(0xFF); continue
        raise ValueError("非法 token: " + tok)
    return pat, msk

def search(img, pat, msk, start, end):
    n = len(pat)
    hits = []
    i = start
    while i + n <= end:
        ok = True
        for k in range(n):
            if msk[k] and img[i + k] != pat[k]:
                ok = False; break
        if ok:
            hits.append(i)
        i += 1
    return hits

def map_pe(path):
    with open(path, 'rb') as f:
        data = f.read()
    assert data[:2] == b'MZ', "not a PE"
    e_lfanew = struct.unpack_from('<I', data, 0x3C)[0]
    nt = e_lfanew
    assert data[nt:nt+4] == b'PE\x00\x00', "bad PE sig"
    # OptionalHeader at nt+24; Machine at nt+4, NumberOfSections nt+6,
    # SizeOfOptionalHeader nt+20, FileHeader size 24
    (machine, nsec, _, _, _, size_opt) = struct.unpack_from('<HHIIIH', data, nt + 4)
    opt = nt + 24
    size_of_image = struct.unpack_from('<I', data, opt + 56)[0]
    img = bytearray(size_of_image)
    sec = opt + size_opt
    for i in range(nsec):
        (name, vsize, vaddr, rawsize, rawptr, _, _, _, _, _) = struct.unpack_from(
            '<8sIIIIIIIII', data, sec + i * 40)
        copy = min(rawsize, vsize)
        if rawptr + copy <= len(data) and vaddr + copy <= size_of_image:
            img[vaddr:vaddr+copy] = data[rawptr:rawptr+copy]
    return img

# 签名表：与 core.cpp kLocTab / 已验证表逐字一致。
# (name, kind, pattern, delta, objSize)  kind: FUNC / PTR / CONST / BLOCK / CLONE
SIGS = [
    ("text_width", "FUNC", "55 8B EC 83 EC 20 89 4D F0 C7 45 F8 00 00 00 00 C7 45 EC 00 00 00 00", 0, 0),
    ("put", "FUNC", "55 8B EC 83 EC 24 89 4D F4 8B 45 F4 0F BE 08 85 C9 75 08", 0, 0),
    ("put_paragraph", "FUNC", "55 8B EC 83 EC 30 89 4D F0 8B 45 F0 0F BE 08 85 C9 74", 0, 0),
    ("center_put", "FUNC", "55 8B EC 83 EC 0C 56 89 4D F8 8B 75 10 2B 75 08 83 C6 01 6A 00 6A 00 6A FF", 0, 0),
    ("put_char", "FUNC", "55 8B EC 83 EC 08 89 4D FC 0F B7 45 10", 0, 0),
    ("upper_case", "FUNC", "55 8B EC 51 89 4D ? 0F BF 45 ? 83 F8 60", 0, 0),
    ("put_ascii", "FUNC", "55 8B EC 83 EC 18 89 4D ? 8B 45 ? 99 2B C2 D1 F8 89 45 ? 8B 45 ? 0F BE 08 85 C9", 0, 0),
    ("put_ascii2", "FUNC", "55 8B EC 83 EC 18 89 4D ? 8B 45 ? 89 45 ? 8B 4D ? 0F BE 11 85 D2", 0, 0),
    ("put_ascii_ch", "FUNC", "55 8B EC 83 EC 0C 89 4D FC 0F B7 45 18 8B 4D FC 0F B7 51 15 3B C2 7C ? 0F B7 45 18 8B 4D FC 0F B7 51 17 3B C2 7F ? 0F B7 45 18 6B C8 07 8B 55 FC 8B 42 19 03 C1 8B 4D FC 0F B7 51 15 6B CA 07 2B C1 89 45 F8 8B 55 FC 8B 42 1D 8B 4D F8 03 41 03 89 45 F4 8B 15", 0, 0),
    ("put_ascii2_ch", "FUNC", "55 8B EC 83 EC 0C 89 4D FC 0F B7 45 18 8B 4D FC 0F B7 51 15 3B C2 7C ? 0F B7 45 18 8B 4D FC 0F B7 51 17 3B C2 7F ? 0F B7 45 18 6B C8 07 8B 55 FC 8B 42 19 03 C1 8B 4D FC 0F B7 51 15 6B CA 07 2B C1 89 45 F8 8B 55 FC 8B 42 1D 8B 4D F8 03 41 03 89 45 F4 8B E5 5D C2 14 00", 0, 0),
    ("blit8_interior", "FUNC", "66 8B 04 43 66 89 47 FE 46 E2 EB 03 FA 59 E2 E2", -0x5A, 0),
    ("put_bmp", "FUNC", "55 8B EC 51 89 4D ? A1 ? ? ? ? 50 8B 4D ? 51 8B 55 ? 52 8B 45 ? 50 8B 4D ? 8B 91 ? ? ? ? 52 8B 45 ? 8B 88 ? ? ? ? 51 E8 ? ? ? ? 8B E5 5D C2 0C 00 CC CC CC CC CC CC CC CC 55 8D 6C 24 8C", 0, 0),
    ("put_wrap", "FUNC", "55 8B EC 6A FF 68 ? ? ? ? 64 A1 00 00 00 00 50 83 EC 38 A1 ? ? ? ? 33 C5 50 8D 45 F4 64 A3 00 00 00 00 89 4D E0", 0, 0),
    # 数据全局：匹配点 + delta 处读 imm32
    ("line_count", "PTR", "83 C4 04 89 45 0C C7 05 ? ? ? ? 01 00 00 00", 8, 4),
    ("hyper_array", "PTR", "C6 45 FF 00 C6 45 FE 00 C7 45 E4 ? ? ? ?", 11, 4),
    ("hyper_count", "PTR", "8B 45 F0 66 89 50 07 33 C9 66 89 0D ? ? ? ?", 12, 2),
    ("font_pal", "PTR", "89 45 F4 8B 15 ? ? ? ? 52 8B 45 F4 50 8B", 5, 4),
    ("use_back", "PTR", "8A 45 FF A2 ? ? ? ? 8B 4D 08 89 0D ? ? ? ?", 4, 1),
    ("oem_table", "PTR", "0F B6 82 ? ? ? ? 83 F8 3F 74 11", 3, 4),
    ("exe_labels", "BLOCK", "53 6D 61 6C 6C 00 00 00 50 52 44 59 00 00 00 00 4C 61 72 67 65 00 00 00 50 52 44 4E", 0, 0),
    ("clone_host", "CLONE", "55 8B EC 83 EC 14 89 4D EC 0F B6 05", 0x0C, 0),  # 只报告命中数（预期 5）
]

# 官方 2.27 备用签名：仅当同名主签名 0 命中时尝试。
# 主签名（上表）全部原样保留 —— 2.10F/2.10E 仍走老路径，互不干扰。
ALT_SIGS = {
    # 2.27 的 put_bmp：call rel32 后多一条 NOP(90)，尾部 CC 由 8 个变 7 个。
    "put_bmp":
        "55 8B EC 51 89 4D ? A1 ? ? ? ? 50 8B 4D ? 51 8B 55 ? 52 8B 45 ? 50"
        " 8B 4D ? 8B 91 ? ? ? ? 52 8B 45 ? 8B 88 ? ? ? ? 51 E8 ? ? ? ? 90"
        " 8B E5 5D C2 0C 00 CC CC CC CC CC CC CC 55 8D 6C 24 8C",
    # 2.27 的标签块：PRDY/PRDN 两个占位串被删，块首直接是 Small/Large/Select。
    "exe_labels":
        "53 6D 61 6C 6C 00 00 00 4C 61 72 67 65 00 00 00"
        " 53 65 6C 65 63 74 00 00 43 68 61 6E 67 65 20 44"
        " 69 73 70 6C 61 79 20 4D 6F 64 65 00",
}

def read_u32(img, off):
    if off < 0 or off + 4 > len(img):
        return None
    return struct.unpack_from('<I', img, off)[0]

def main():
    for path in sys.argv[1:]:
        print("==== " + path + " ====")
        img = map_pe(path)
        print("映像大小 = %d (0x%X)" % (len(img), len(img)))
        for (name, kind, patstr, delta, objsize) in SIGS:
            pat, msk = parse_hex_pat(patstr)
            # 全映像搜（exe_labels 在 .rdata，其余在 .text，但全搜最稳）
            hits = search(img, pat, msk, 0, len(img))
            which = "主"
            # 主签名落空 → 试 2.27 备用签名；与 core.cpp LocateAll 的逻辑一致。
            if not hits and name in ALT_SIGS:
                pat, msk = parse_hex_pat(ALT_SIGS[name])
                hits = search(img, pat, msk, 0, len(img))
                which = "备"
            if kind == "FUNC":
                # 函数入口 = 第一命中 + delta，并校验 55 8B EC
                if not hits:
                    print("  [X] %-14s 0 命中" % name); continue
                addr = hits[0] + delta
                okp = img[addr] == 0x55 and img[addr+1] == 0x8B and img[addr+2] == 0xEC
                print("  %s %-14s [%s] 命中%d  入口=0x%X %s" % (
                    "OK " if (len(hits) == 1 and okp) else "!! ",
                    name, which, len(hits), BASE + addr, "" if okp else "序言校验失败"))
            elif kind == "PTR":
                if not hits:
                    print("  [X] %-14s 0 命中" % name); continue
                # 命中点 + delta 处的 imm32 已是全局的绝对 VA（同 core.cpp ReadImm32）
                tgtva = read_u32(img, hits[0] + delta)
                print("  %s %-14s [%s] 命中%d  目标=0x%X" % (
                    "OK " if len(hits) == 1 else "!! ", name, which, len(hits), tgtva or 0))
            elif kind == "BLOCK":
                print("  %s %-14s [%s] 命中%d  首=0x%X" % (
                    "OK " if len(hits) == 1 else "!! ", name, which, len(hits),
                    BASE + hits[0] if hits else 0))
            elif kind == "CLONE":
                print("  -- %-14s 命中%d (预期 5)" % (name, len(hits)))
        # clone 派生：取第一命中，读三个 imm32（全局 VA），确认它们落在映像内。
        # 注意：解析出的是全局变量的「地址」，插件存的就是这个地址；全局的
        # 值（1280x960 等）在静态文件里是零初始化，运行期才被游戏填入，
        # 所以这里不读值，只验证三个 VA 是合法映像内地址。
        cp, _, = parse_hex_pat("55 8B EC 83 EC 14 89 4D EC 0F B6 05")
        ch = search(img, cp, _, 0, len(img))
        if ch:
            base = ch[0]
            wf_va = read_u32(img, base + 0x0C) or 0   # win_flag: byte 全局 VA
            sh_va = read_u32(img, base + 0x15) or 0   # screen_h: dword 全局 VA
            sw_va = read_u32(img, base + 0x3B) or 0   # screen_w: dword 全局 VA
            def in_img(va):
                return BASE <= va < BASE + len(img)
            ok = in_img(wf_va) and in_img(sh_va) and in_img(sw_va)
            print("  [派生] clone#0 @0x%X  win_flag=0x%X screen_h=0x%X screen_w=0x%X  %s" % (
                BASE + base, wf_va, sh_va, sw_va,
                "OK (全局 VA 均在映像内)" if ok else "!! VA 越界"))
        print()

if __name__ == '__main__':
    main()
