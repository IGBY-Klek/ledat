# ledat

连缘Project（Len'en Project）系列 **Le01–Le04** 的 `dat.led` 解包 / 重打包工具。

游戏目录里的 `dat.led` 并不是东方 thdat 那种格式，而是 **DxLib 的 DXA v6 归档**（DxLib 3.16f），
JynX 只是把扩展名改成了 `.led`。本工具内置该系列使用的 12 字节异或密钥，开箱即用。

## 支持作品

| # | 日文标题 | 英文标题 | 归档内文件数 |
|---|---|---|---|
| 01 | 連縁无現里 | Evanescent Existence | 562 |
| 02 | 連縁蛇叢釼 | Earthen Miraculous Sword | 562 |
| 03 | 連縁霊烈傳 | Reactivate Majestical Imperial | 715 |
| 04 | 連縁天影戦記 | Brilliant Pagoda or Haze Castle | — |

四作使用相同的 DXA v6 结构与相同的 12 字节密钥。Le01–Le03 已在本机完整解包并逐张校验 PNG，
Le04 同格式可用；如果以后某一作换了密钥，用 `--key` 指定即可。

## 下载 / 使用

到 [Releases](https://github.com/IGBY-Klek/ledat/releases) 下载 `ledat.exe`（单文件，无需 Python），
或者直接运行源码 `ledat.py`（Python 3.8+，无第三方依赖）。

```bat
ledat.exe info    dat.led
ledat.exe list    dat.led
ledat.exe extract dat.led -o out
ledat.exe pack    out -o dat_new.led
ledat.exe --version
```

| 命令 | 作用 |
|---|---|
| `info` | 版本、表位置、文件数、原始 / 存储大小 |
| `list` | 每个文件的压缩方式（`store` / `lz`）、大小、路径 |
| `extract` | 按原目录树解包，Shift-JIS 文件名自动转 Unicode |
| `pack` | 把目录重新打包成游戏可读的 `dat.led`（store 模式） |

示例：

```
> ledat.exe info dat.led
archive      : dat.led
format       : DXA v6 (DxLib 3.16f)
file size    : 127808428 bytes
data start   : 48
table start  : 127752572
table size   : 55856
code page    : 932
directories  : 18
files        : 562
raw size     : 130051339 bytes
stored size  : 127751729 bytes
```

## 格式要点

`dat.led` = 48 字节头 + 文件数据区 + 名称表 + 文件表 + 目录表。

```
偏移 0    DXARC_HEAD (48 字节)
  0   WORD   Head        = 0x5844 ("DX")
  2   WORD   Version     = 6
  4   DWORD  HeadSize    = 名称表 + 文件表 + 目录表 的总大小
  8   QWORD  DataStartAddress          = 48
  16  QWORD  FileNameTableStartAddress = 48 + 全部文件数据大小
  24  QWORD  FileTableStartAddress       (相对名称表起点)
  32  QWORD  DirectoryTableStartAddress  (相对名称表起点)
  40  QWORD  CharCodeFormat = 932 (Shift-JIS)
```

三层加密都用同一组 12 字节密钥，但**相位不同**：

1. 头部 48 字节：从相位 0 异或；
2. 表区（`HeadSize` 字节）：从相位 0 异或；
3. 每个文件的数据：从相位 `File->DataSize`（**解压前**的原始大小）开始异或。

第 3 条是 DxLib 的老习惯，也是最初只按相位 0 解密时表区仍花屏的原因。

文件头 `DXARC_FILEHEAD`（64 字节）：

```
NameAddress, Attributes, Create, LastAccess, LastWrite,
DataAddress, DataSize, PressDataSize
```

`PressDataSize == 0xFFFFFFFFFFFFFFFF` 表示未压缩；否则是 DxLib 自有 LZ：

```
DWORD 解压后大小
DWORD 压缩块总大小（含这 9 字节头）
BYTE  转义码 keycode
...   从偏移 9 开始的 LZ77 流
```

名称表每项：

```
WORD 长度/4, WORD parity, 大写名(4 字节对齐), 原名(4 字节对齐)
```

`parity` 是大写名各字节之和的低 16 位；根目录的空名长度为 0。

目录表每项 32 字节：

```
DirectoryAddress（自己的文件头偏移）, ParentDirectoryAddress,
FileHeadNum, FileHeadAddress
```

根目录在表偏移 0，父目录为 `0xFFFFFFFFFFFFFFFF`。

## 重新打包

`pack` 使用 store 模式（`PressDataSize = -1`），游戏可以直接读取。原档压缩率本来就极低
（Le01：130,051,339 → 127,751,729，只省 1.8%），所以重打包体积只比原档大约 1.8%。

已做过的验证：解包 → 重新打包 → 再解包，562 个文件逐字节一致。

重新打包后请保留原 `dat.led` 备份；替换前确认游戏已退出。

## 不支持

- `demo_dat\demo_*.led`：回放数据，自有格式；
- `save_dat\save_*.led`：存档，自有格式；
- 其他 DxLib 游戏的 `.dat` / `.led`：如果也是 DXA v6，可以试 `--key`，但本工具只保证连缘 01–04。

## 构建

```bat
python -m pip install pyinstaller
pyinstaller --onefile --name ledat ledat.py
```

产物在 `dist\ledat.exe`。

## 测试

```bat
python -m unittest discover -s tests
```

测试会构造临时目录，做 pack → extract 往返比对，不需要游戏文件。

## License

MIT，见 [LICENSE](LICENSE)。

本工具仅用于解包 / 研究自己合法持有的游戏文件，请勿分发游戏资源本身。
