# ビルド・テスト・リリース

## 必要なもの

- Windows 10 / 11 x64
- Visual Studio 2022 Build Tools（C++ x64 ツールチェーン、CMake、Ninja 同梱のもの）または Visual Studio 2022
- Git、PowerShell 5.1 以上
- （テストを実行する場合のみ）Python 3

## ビルド手順

```powershell
# リポジトリを取得（libjxl はサブモジュール。build.ps1 が必要なものを初期化します）
git clone <repository-url> pljxl
cd pljxl

# テストも実行する場合は Python 仮想環境を用意
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r tests\requirements.txt

# サブモジュール初期化〜ビルド〜dist 作成〜テストまで自動
.\build.ps1

# クリーンビルド
.\build.ps1 -Clean

# テストをスキップしてビルドのみ
.\build.ps1 -SkipTests
```

バージョンはリポジトリ直下の `VERSION` から読み込まれます。`-Version` のような上書き引数はありません。バージョン更新は `tools\release.ps1` で行います。

### `build.ps1` の引数

| 引数 | 説明 |
|---|---|
| `-Clean` | `build\`、`dist\` を削除してからビルド |
| `-SkipTests` | Python テストを実行しない |

### `build.ps1` が行うこと

1. `VERSION` を読み込んで SemVer を検証し、`tools\check-version.ps1` で `VERSION`・`README.md`・`docs\build.md` のバージョン表記の一致を確認（失敗時はビルドしない）。
2. ルートの `libjxl` サブモジュール（未初期化なら）と、その中で必要なサブモジュール（`third_party/highway` / `third_party/brotli` / `third_party/skcms`）を `--depth 1` で初期化（`lcms` / `sjpeg` / `libpng` / `zlib` / `libjpeg-turbo` / `googletest` / `testdata` は未使用のため省略）。
3. libjxl を `build\libjxl` で CMake + Ninja 構成し、静的ライブラリ `jxl` / `jxl_cms` / `jxl_threads` をビルド。
   - `BUILD_SHARED_LIBS=OFF`、`JPEGXL_STATIC=ON`（`/MT` の静的実行ファイル）、`BUILD_TESTING=OFF`
   - `JPEGXL_ENABLE_TOOLS/DEVTOOLS/BENCHMARK/EXAMPLES/DOXYGEN/MANPAGES/JNI/OPENEXR/SJPEG/VIEWERS/PLUGINS/TCMALLOC/COVERAGE/FUZZERS=OFF`
   - `JPEGXL_ENABLE_SKCMS=ON`（skcms を使用）、`JPEGXL_ENABLE_TRANSCODE_JPEG=ON`（JPEG 可逆トランスコード）、`JPEGXL_ENABLE_BOXES=ON`（Exif ボックス）
   - ビルドターゲットは `jxl` / `jxl_threads` / `jxl_cms` のみ（tools や cjxl/djxl はビルドしない）
4. `pljxl\` の `pljxl.exe` とテスト用の `jxlprobe.exe` を `build\pljxl` でビルド（libjxl の静的ライブラリ、Highway、Brotli、WIC をリンク）。`pljxl\CMakeLists.txt` は `VERSION` を直接読み込むため、CMake のキャッシュや環境変数に古いバージョンが残ることはない。
   - `jxlprobe.exe` はテスト専用の補助ツール（出力 `.jxl` の元 ICC / Exif ボックス / 基本情報を libjxl デコーダ API で検査する）。配布物には含めない。
5. 配布用フォルダ `dist\` を作成する。
   - `pljxl.exe`・`pljxl.ini`・`README.md`・`docs\`・`LICENSE`・`THIRD_PARTY_NOTICES.md`・`licenses\`（`jxl-LICENSE` / `jxl-PATENTS` / `LICENSE.highway` / `LICENSE.brotli` / `LICENSE.skcms` / `LICENSE.pltools-common` の 6 ファイル）
   - `build\jxl-version.txt`（`<libjxl-version>-<short-commit>` 形式、CI の zip 名用）をサブモジュールの上流コミットと `libjxl\lib\CMakeLists.txt` のバージョンから生成する。
   - パッケージ後に `dist\pljxl.exe --version` を実行し、出力が `pljxl <VERSION> ` で始まることを検証する（不一致ならビルド失敗）。

- 3〜4 の CMake 構成では `pljxl\trim_paths.cmake` を `CMAKE_PROJECT_INCLUDE` で注入し、MSVC の `/d1trimfile:<リポジトリルート>` を全コンパイル（highway / brotli / libjxl / pljxl）に適用します。これにより `__FILE__` にビルド環境の絶対パスが残りません（リポジトリには特定のユーザー名やパスをハードコードしません）。
- 新しい CMake（4 系以降）では、古い `cmake_minimum_required` を持つ third_party がエラーになるため、全構成に `-DCMAKE_POLICY_VERSION_MINIMUM=3.5` を渡しています（古い CMake では無視されます）。
- ビルドログは `build\*.log` に出力されます（Git 管理外）。

## テスト

`.venv`（`tests\requirements.txt` のパッケージ入り）がある場合、`build.ps1` は最後に `tests\run_tests.py` を実行します。手動で実行する場合:

```powershell
# 合成テスト画像を tests\data に生成（外部写真は不要）
.\.venv\Scripts\python.exe tests\make_testdata.py

# ローカルの JPEG 写真を画素ソースに使いたい場合（任意）
.\.venv\Scripts\python.exe tests\make_testdata.py --samples C:\path\to\photos

# テスト実行
.\.venv\Scripts\python.exe tests\run_tests.py
```

- `tests\make_testdata.py` は合成画像（1800×1200、sRGB ICC、GPS を含む EXIF、合成の広色域 ICC プロファイル「Test Wide Gamut RGB」）を生成します。DxO のサンプル写真など外部の素材には依存しません。
- 生成される `tests\data\` と `tests\work\` は Git 管理外です（`.gitignore` 済み）。
- テストは `imagecodecs`（libjxl ベース）で出力 `.jxl` をデコードして検証し、`jxlprobe.exe`（libjxl デコーダ API）で元 ICC プロファイル・Exif ボックス・codestream ヘッダを検証します。
- テスト内容: `--version` 出力と `VERSION` の一致、16bit/8bit TIFF（無圧縮・LZW・Deflate/ZIP・PackBits）、16bit/8bit PNG、RGBA PNG、JPEG（可逆トランスコードのビット完全再構成を含む）、BMP / GIF（画素のみの入力）、グレースケール 16bit、広色域 ICC（ロスレスでバイト完全一致）、ロスレス（`--lossless` / `-q 100` / `-d 0` / progressive lossless）のビット完全一致、非可逆出力の既定 8bit（16bit 入力でも 8bit 出力、`--lossy-bits 10|12|16` で各深度の 16bit 出力と `note:`、16bit 入力の精度が 8bit 入力より優れること、`--lossy-bits` の不正値・ini 設定・CLI 上書き、8bit 入力は指定に関係なく 8bit、ロスレスは `--lossy-bits` を無視して 16bit 完全一致）、EXIF 保持（GPS 含む）と Orientation の codestream 反映、XMP 保持（TIFF タグ 700・ビッグエンディアン TIFF・PNG 非圧縮 iTXt・JPEG APP1 標準 XMP・`xml ` ボックスのバイト一致）、XMP のみの画像でのコンテナ生成、圧縮 iTXt XMP の展開・破損時の警告スキップ / Extended XMP / 70KB XMP の警告・スキップ／全量保持、`--no-xmp` と ini `keep_xmp=false`、`_DxO` / `_openWith` / 任意接尾辞（ini の `temp_suffixes`・CLI の `--temp-suffix`）の命名・削除・`--keep-temp`、上書き/連番、`--no-overwrite`、パス別名での自己上書き防止、`jpeg_transcode` の auto/on/off と CMYK JPEG のフォールバック、メタデータ除去フラグとトランスコードの関係、`--no-exif` / `--no-icc` / `--no-xmp`、effort / threads / progressive オプション、CLI 優先順位、ini 読み込みと CLI 上書き、複数ファイル、エラー処理、Unicode パス、壊れた EXIF ポインタ・巨大 eXIf を持つ画像の耐性、ログ出力。

## ディレクトリ構成

```
pljxl\
├─ .gitignore
├─ .gitmodules                  libjxl（git サブモジュール、固定コミット 191cf7e1）
├─ .github\workflows\build.yml  GitHub Actions（ビルド・テスト・タグリリース）
├─ VERSION                      バージョンの単一情報源（SemVer 1 行）
├─ LICENSE                      本プロジェクトのライセンス（BSD-3-Clause）
├─ THIRD_PARTY_NOTICES.md       依存ライブラリのライセンス一覧
├─ README.md                    入口ドキュメント
├─ build.ps1                    ビルドスクリプト
├─ docs\                        詳細ドキュメント（usage / configuration / build / technical）
├─ tools\
│  ├─ check-version.ps1         VERSION・README・docs の整合チェック
│  └─ release.ps1               バージョン更新・テスト・コミット・タグ作成
├─ common\                      共有コア（固定コミットを取り込み）
│  ├─ pltools-common\           https://github.com/QuunQuickKick/plcommon のスナップショット
│  └─ pltools-common.pin.json   出所コミットと全ファイルの SHA-256
├─ libjxl\                      libjxl/libjxl（git サブモジュール、固定コミット 191cf7e1）
├─ pljxl\                       pljxl のソース
│  ├─ CMakeLists.txt
│  ├─ pljxl.ini
│  ├─ trim_paths.cmake          ビルド時の絶対パス除去
│  └─ src\ (main.cc, win_decode.cc, encode.cc ...)
├─ tests\
│  ├─ make_testdata.py          合成テスト画像の生成
│  ├─ run_tests.py              エンドツーエンドテスト
│  ├─ jxl_probe.c               テスト用の JXL 検査ツール（jxlprobe.exe）
│  └─ requirements.txt          テスト用 Python パッケージ
├─ dist\                        配布物（Git 管理外）
├─ build\ .venv\                ビルド・テスト生成物（Git 管理外）
└─ tests\data\ tests\work\      生成テストデータ（Git 管理外）
```

## CI/CD（GitHub Actions）

`.github\workflows\build.yml` が以下を実行します。

- **トリガー**: `main` への push、Pull Request、`v*` タグの push、手動実行（`workflow_dispatch`）
- **build ジョブ（`windows-latest`）**
  1. チェックアウト（サブモジュールは取得せず、`build.ps1` に取得させる）
  2. Python 3.13 のセットアップと `.venv` へのテスト依存インストール
  3. `VERSION` を読んで SemVer を検証。タグビルド時はタグ名 `v<version>` と `VERSION` が一致するか検証（不一致なら失敗）
  4. `.\build.ps1`（引数なし）でビルド＋テスト（`build.ps1` が `tools\check-version.ps1` と `dist\pljxl.exe --version` の一致も検証）
  5. `dist\*` を `pljxl-<version>-windows-x64.zip`（タグ以外は `pljxl-dev-windows-x64.zip`）に圧縮し、artifact `release-zips` として保存
- **release ジョブ（`v*` タグのみ、`ubuntu-latest`、`contents: write`）**
  - artifact をダウンロードし、`gh release create` で GitHub Release を作成（`--generate-notes`）して zip を添付。タグに `-` が含まれる場合（例: `v0.2.0-beta.1`）は Pre-release として作成

### バージョン管理とリリース

- バージョンの正はリポジトリ直下の `VERSION`（1 行の SemVer）。`pljxl\CMakeLists.txt` は `VERSION` を直接読み込んでコンパイル定義に埋め込みます。
- **バージョン更新は、明示的な指示があったときだけ実行します。** 機能追加・修正・レビュー対応などに合わせて自動的にバージョンを上げたり、タグを作成したりしません。
- バージョン更新は `tools\release.ps1` で行います。`VERSION` やドキュメントのバージョン表記を手で書き換えないでください。

```powershell
# 例: 修正のみ -> patch、機能追加 -> minor、破壊的変更 -> major
.\tools\release.ps1 -Bump patch

# プレリリースなど任意のバージョンを指定する場合（現在より大きい SemVer）
.\tools\release.ps1 -Version 0.3.0-beta.1

# ローカルでコミット・タグ作成後、origin へ push して GitHub Actions のリリースを起動
.\tools\release.ps1 -Bump minor -Push
```

`release.ps1` の動作:

1. `main` ブランチ・作業ツリーがクリーンであることを確認（`-Push` 時は `origin` の存在も最初に確認）。`-Bump` は現在の `VERSION` がプレリリースでない場合のみ使用可能
2. 新しいバージョンを計算し、`VERSION`・`README.md` の `**バージョン: X**`・`docs\build.md` の `現在のバージョン: **X**` を更新（各 1 箇所に一致しない場合は失敗）
3. `tools\check-version.ps1` と `.\build.ps1`（全テスト付き）を実行。失敗時は 3 ファイルの変更を元に戻して終了
4. `VERSION`・`README.md`・`docs\build.md` のみをコミット（メッセージ `Release v<version>`）し、注釈付きタグ `v<version>` を作成
5. `tools\check-version.ps1 -Tag v<version> -RequireHeadTag` でタグと HEAD の一致を確認
6. `-Push` なし: ローカルで完了（push 用コマンドを表示）。`-Push` あり: `main` とタグを `origin` へ push

- タグを push すると GitHub Actions がビルド・テスト・zip 作成を行い、Releases に `v<version>` と `pljxl-<version>-windows-x64.zip` が作成されます。タグに `-` が含まれる場合（例: `v0.3.0-beta.1`）は Pre-release になります。
- 未公開のリポジトリ（`origin` なし）では `-Push` はエラーになります。公開指示があるまでは `-Push` を付けずにローカルで版を更新し、公開時に push します。
- zip の中身: `pljxl.exe` / `pljxl.ini` / `README.md` / `docs\` / `LICENSE` / `THIRD_PARTY_NOTICES.md` / `licenses\` 6 ファイル。
- タグ名と `VERSION` が一致しない場合、CI のビルドジョブが失敗しリリースされません。

バージョン整合チェック（`tools\check-version.ps1`）:

- 引数なし: `VERSION` の SemVer 検証と、`README.md`・`docs\build.md` のバージョン表記の一致を確認
- `-Tag v<version>`: タグ名が `v` + `VERSION` と一致することを追加確認
- `-Tag v<version> -RequireHeadTag`: `HEAD` にまさにそのタグが付いていることも確認

手動で行う場合の最低手順（スクリプトが使えない緊急時）:

1. `VERSION`・`README.md` のバージョン行・`docs\build.md` の現在バージョン行を同じ値に更新
2. `.\tools\check-version.ps1` と `.\build.ps1` が通ることを確認
3. `git add VERSION README.md docs\build.md` → `git commit -m "Release v<version>"`
4. `git tag -a v<version> -m "pljxl v<version>"`
5. `.\tools\check-version.ps1 -Tag v<version> -RequireHeadTag` を確認
6. 公開する場合のみ `git push origin main` と `git push origin v<version>`

## バージョン運用

SemVer の `0.y.z`（初期開発）で運用します。

- 現在のバージョン: **0.1.0**
- `0.1.0` — 初期プレビュー。PhotoLab 9 中間ファイルの自動処理、16bit TIFF / PNG 入力、非可逆 JXL（既定 8bit、`--lossy-bits 10|12|16`）、16bit 完全可逆（modular）、JPEG 可逆トランスコード、ICC / EXIF / XMP 保持、進捗表示、複数入力の並列処理（`jobs` / `--jobs`）、libjxl の v0.13.0 以降の修正（固定コミット `191cf7e1`）を含む
- `0.1.1` — バグ修正・ドキュメントのみ
- `0.2.0` — オプション追加、設定キー追加、出力名や挙動の変更（0.x では破壊的変更も minor 側で吸収）
- `1.0.0` — CLI オプション・`pljxl.ini` のキー・出力命名規則が固まり、実運用を経てから
- バージョンの更新は `tools\release.ps1` のみで行い、`VERSION`・`README.md`・`docs\build.md` の 3 箇所が自動で更新されます。手動で複数箇所を書き換えないでください。
- 過去のバージョンには遡ってタグを作成しません（タグは今後のバージョン更新時から付与）。
- 現在のバージョンは `VERSION` ファイル、`--version` の出力、ログのヘッダで確認できます。
- リンクする libjxl のバージョンは `--version` とログのヘッダ（`libjxl 0.14.0 git 191cf7e`）で確認できます。
