# pljxl

Google の [libjxl](https://github.com/libjxl/libjxl)（JPEG XL リファレンス実装）を Windows x64 向けにビルドし、DxO PhotoLab 9 の「アプリケーションへエクスポート」から使えるようにした非公式ツールです。TIFF / PNG（8/16bit）を Windows 標準の WIC で読み、ICC プロファイル・EXIF・XMP を保持したまま JPEG XL（`.jxl`）にエンコードします。JPEG 入力は既定で可逆トランスコードします。

> **非公式プロジェクトについて**
> 本プロジェクトは Google や DxO Labs とは無関係の非公式ツールであり、提携・承認・スポンサー関係はありません。
> DxO および PhotoLab は DxO Labs の商標、Google および libjxl / JPEG XL は Google LLC の商標またはプロジェクトです。

**バージョン: 0.1.0**（初期プレビュー） ／ Windows 10・11 x64 ／ ライセンス: BSD-3-Clause

## 特徴

- PhotoLab 9 の中間ファイル（`元名_DxO.tif`、`元名_openWith.tif`）を自動処理し、`元名_jxl.jxl` を生成して中間 TIFF を削除
- 16bit TIFF / PNG を 16bit のまま libjxl に渡す（8bit に丸めない）
- 非可逆（既定）の JXL 出力は 8bit。Windows 11 のフォト／エクスプローラの WIC デコーダが 8bit 超の JXL を誤表示する問題を回避する（`--lossy-bits 10|12|16` で 10/12/16bit の非可逆出力も選択可能、16bit 入力のみ）
- ロスレス（`--lossless` / `lossless=true`）は modular モードで 16bit を完全可逆保存。ICC もバイト単位で保持
- 既定は損失あり `distance=1.0`（視覚的にロスレス）。`quality`（1〜100、100 はロスレス）や `distance` で調整可能
- JPEG 入力は `JxlEncoderAddJPEGFrame` による**可逆トランスコード**（元の JPEG を完全再構成可能、既定 `jpeg_transcode=auto`。EXIF・ICC・XMP をすべて保持する設定のときのみ実行）
- ICC プロファイルと EXIF（カメラ・レンズ・露出・撮影日時・GPS など）を保持。EXIF の Orientation は JPEG XL の orientation にも反映
- XMP を JXL の `xml ` ボックスとして保持（TIFF タグ 700 / PNG iTXt / JPEG APP1 XMP、`--no-xmp` で無効化）
- effort（1〜10）、progressive、スレッド数（自動／指定）に対応
- 進捗表示: ターミナルでは複数ファイル処理時に簡単な進捗バー、PhotoLab から起動された場合（コンソールなし）は小さな進捗ウィンドウを表示（`--no-progress` / `progress=false` で無効）
- 静的リンクの x64 バイナリ（VC++ ランタイム不要）。`pljxl-<version>-windows-x64.zip` の 1 配布物

## ダウンロード

GitHub の Releases から **`pljxl-<version>-windows-x64.zip`** をダウンロードできます。

展開し、`pljxl.exe` と `pljxl.ini` を同じフォルダに置いたまま使います。

## クイックスタート（PhotoLab 9）

1. zip を任意のフォルダ（例: `C:\Tools\jxl\`）に展開する
2. PhotoLab 9 で画像を選択 → **「画像」→「エクスポート」→「アプリケーション…」**（英語 UI: Image → Export to → Application…）
3. **「参照 / Browse」** で `pljxl.exe` を選択
4. 形式を **TIFF**、ビット深度を **16 ビット**、カラープロファイルを埋め込み、EXIF を含める設定にしてエクスポート
5. 元画像と同じフォルダに **`元名_jxl.jxl`** が生成され、中間の `元名_DxO.tif` は自動削除されます

詳しい手順・注意点は [docs/usage.md](docs/usage.md) を参照してください。

## コマンドライン例

```powershell
# 既定設定でエンコード（photo.tif -> photo_jxl.jxl、損失あり distance=1.0）
.\dist\pljxl.exe photo.tif

# 完全可逆（16bit 保持、modular）
.\dist\pljxl.exe --lossless photo.tif

# 16bit 入力から 10/12/16bit の非可逆 JXL を出力（libjxl 系ビューア向け）
.\dist\pljxl.exe --lossy-bits 16 photo.tif

# 出力先と接尾辞を指定、quality 92、effort 8、progressive
.\dist\pljxl.exe -o D:\Export --suffix "" -q 92 -e 8 -p photo.tif

# PhotoLab の中間ファイルを処理（NZ6_1222_DxO.tif -> NZ6_1222_jxl.jxl）
.\dist\pljxl.exe NZ6_1222_DxO.tif

# JPEG を可逆トランスコード（元の JPEG を完全再構成可能）
.\dist\pljxl.exe photo.jpg

# JPEG を画素として再エンコード（quality/distance を適用）
.\dist\pljxl.exe --jpeg-transcode off -q 90 photo.jpg
```

オプション一覧・終了コード・トラブルシューティングは [docs/usage.md](docs/usage.md)、設定ファイルは [docs/configuration.md](docs/configuration.md) を参照してください。

## ドキュメント

| ドキュメント | 内容 |
|---|---|
| [docs/usage.md](docs/usage.md) | PhotoLab 9 との連携手順、CLI リファレンス、トラブルシューティング |
| [docs/configuration.md](docs/configuration.md) | `pljxl.ini` の設定項目、おすすめ設定、圧縮サイズの目安、制限事項 |
| [docs/build.md](docs/build.md) | ビルド・テスト手順、CI/CD、タグリリース運用、バージョン運用 |
| [docs/technical.md](docs/technical.md) | 処理フロー、安全性設計、libjxl API の使い方、依存・リンク構成、サブモジュールとパス除去 |
| [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) | 依存ライブラリのライセンス一覧 |
| [LICENSE](LICENSE) | 本プロジェクトのライセンス（BSD-3-Clause） |

## ビルド

```powershell
git clone <repository-url> pljxl
cd pljxl
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tests\requirements.txt
.\build.ps1
```

- 必要なもの: Windows 10/11 x64、Visual Studio 2022 Build Tools（C++ x64、CMake、Ninja）、Git、PowerShell 5.1+、テスト用に Python 3
- `libjxl` はサブモジュールとして commit 固定で参照します（現在は v0.13.0 以降の修正を含む main の `191cf7e1`、2026-12-16。`--version` 上の libjxl バージョンは 0.14.0）。`build.ps1` が必要なサブモジュール（highway / brotli / skcms）だけ取得します（リポジトリにソースは含めません）
- クリーンビルドは `-Clean`、テスト省略は `-SkipTests`。バージョンは `VERSION` ファイルで管理し、更新は `tools\release.ps1` で行います（[docs/build.md](docs/build.md) 参照）
- 詳細は [docs/build.md](docs/build.md) を参照してください

## ライセンス

- 本プロジェクトのコードは **BSD-3-Clause**（Copyright (c) 2026 QQK）です。[LICENSE](LICENSE) を参照してください。
- 共通コア（`common\pltools-common\`、[plcommon](https://github.com/QuunQuickKick/plcommon) の固定コミット取り込み）は BSD-3-Clause（Copyright (c) 2026 QQK）です。ライセンス全文は `dist\licenses\LICENSE.pltools-common` に同梱しています。
- libjxl は BSD-3-Clause（Copyright (c) the JPEG XL Project Authors、`PATENTS` の追加特許許諾を含む）です。その他の依存ライブラリ（Highway、Brotli、skcms）のライセンスと著作権表示は [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) および `dist\licenses\` を参照してください。
