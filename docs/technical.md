# 技術メモ

## `pljxl.exe` の処理フロー

1. **起動・設定**
   - GUI サブシステムの exe（`wWinMain`）。PhotoLab から起動してもコンソールウィンドウを出さない。ターミナルから起動された場合は親のコンソールへ進捗を書き出し、リダイレクト時は進捗を表示しない。コンソールがなく、標準出力・標準エラーがパイプやファイルへリダイレクトされていない場合だけ進捗ウィンドウを表示する。
   - `CommandLineToArgvW` で引数を取得（PhotoLab は `"パス"` 形式で渡す）。
   - exe と同じフォルダの `pljxl.ini` を読み込み、CLI 引数で上書きする。
   - ログは `%LOCALAPPDATA%\pljxl\pljxl.log` に追記（2MB で `.old` にローテーション）。コンソールがない状態でエラーになった場合はメッセージボックスを表示。
   - **進捗表示**（`Output` クラスと `progress_window.cc`）: `progress=true` かつ `--quiet` でないとき、実行環境に応じて 2 通りを使い分ける。どちらもログファイルには書かず、`--no-progress` / `progress=false` で無効化できる。
     - コンソールあり（`GetConsoleWindow() != nullptr`）: 入力が 2 件以上のとき、stdout が実コンソール（`GetConsoleMode` 成功）に限り `[####----]  50% ( 5/10)` 形式の 1 行を `\r` で上書き更新する（バー長は `GetConsoleScreenBufferInfo` の可視幅に合わせて 20 文字を上限に調整し、前回より短い文字列は空白で埋めて消す）。通常の出力（`Info` / `Error` / `Raw`）の直前と `Close()` 時にバー行を消去。`Output::Init` は stdout がリダイレクトされていても親コンソールへの `AttachConsole` を試み、コンソール起動かどうかの判定に使う。
     - コンソールがなく、標準出力・標準エラーがパイプやファイルへリダイレクトされていない場合（`GetFileType` が `FILE_TYPE_PIPE` / `FILE_TYPE_DISK` でない。PhotoLab 起動時など）: `pl::ProgressWindow`（`progress_window.h/.cc`）が専用 UI スレッドで小さな最前面ウィンドウ（`WS_EX_TOPMOST | WS_EX_TOOLWINDOW`、タイトル `pljxl <version>`、クライアント 340×68）を作成し、GDI で進捗バーと `% ( done / total )` を描画する。1 ファイルのみのときは 80ms タイマーで不定形バーをアニメーション表示（`Processing...`）。`Start()` はウィンドウの作成・表示完了まで最大 3 秒待ち、スレッド作成・ウィンドウ作成に失敗した場合は進捗表示なしで処理を続行する。進捗は 1 ファイル処理するごとに `Update(done)` で更新し、処理完了時に `WM_CLOSE` で閉じて UI スレッドを join する。ユーザーがウィンドウを閉じた場合も処理は継続する。
2. **入力判定と JPEG 可逆トランスコード（`main.cc`）**
   - ファイル先頭のマジックバイトで JPEG（`FF D8 FF`）を判定。
   - `jpeg_transcode` が `auto`/`on` で、`keep_exif`・`keep_icc`・`keep_xmp` がすべて true の場合、ファイル全体を読み込み（上限 512 MiB）`EncodeJxlFromJpeg()` を呼ぶ。false のフラグがあるときは `auto` は画素パスへフォールバックし、`on` はエラーにする。
   - `EncodeJxlFromJpeg()` は `JxlEncoderStoreJPEGMetadata(TRUE)` + `JxlEncoderAddJPEGFrame()` で JPEG ビットストリームを直接トランスコード（コンテナ必須）。成功時は WIC デコードを行わない。
   - `auto` で失敗した場合（CMYK JPEG など）はノートを出力して WIC 画素エンコードへフォールバック。`on` の場合はエラー終了。
   - 進行ログ用の解像度は JPEG の SOF マーカーから自前で読む。トランスコード時の `ICC/EXIF/XMP yes/no` は、読み込んだ JPEG の APP マーカー（APP2 ICC_PROFILE / APP1 Exif / APP1 標準 XMP）を `ScanJpegMarkers()` で走査した結果を表示する。
3. **デコード（`win_decode.cc`、画素パス）**
   - ファイル先頭のマジックバイトで形式（TIFF / PNG / JPEG / BMP / GIF）を判定。
   - WIC で 1 フレーム目を読み込み、ネイティブのピクセル形式から 8/16bit・RGB/グレーを判定して `24bppRGB` / `48bppRGB` / `8bppGray` / `16bppGray` に変換。
   - 16bit 入力は 16bit のまま保持する。
   - **ICC**: `GetColorContexts` から取得（PNG の iCCP、TIFF のタグ 34675 へのフォールバックあり）。サイズ上限と `acsp` シグネチャを検証。
   - **EXIF**: JPEG は APP1 の `Exif\0\0` セグメント、PNG は `eXIf` チャンクを取得。TIFF はクラシック TIFF の IFD を直接解析し（`tiff_exif.cc`）、IFD0 の未知タグ・Rating、ExifIFD / GPS / Interop の全タグ、MakerNote のバイト列を保持した EXIF APP1 を構築する。画像構造タグと IFD1 サムネイルはコピーしない。BigTIFF や解析失敗時は WIC のメタデータリーダーから再構築し `note:` を出す。16 MiB を超える場合は MakerNote → UserComment などの順で省略して `note:` を出す。
   - **XMP**（`exif.cc`）: JPEG は APP1 標準 XMP（`http://ns.adobe.com/xap/1.0/\0`）を 1 パスで EXIF と同時に取得（Extended XMP セグメントは検出時に警告、ペイロードは保持しない）。PNG は `iTXt` / `tEXt` / `zTXt` の `XML:com.adobe.xmp`（非圧縮・zlib 圧縮の両方。壊れた圧縮データは警告スキップ）。TIFF は WIC の `/ifd/{ushort=700}`（PROPVARIANT の型ゆれを吸収）→ 取得できなければクラシック TIFF の IFD0 タグ 700 を直接解析（リトル／ビッグ両対応、型 1/2/7。IFD0 とタグ値だけをシーク読み出しするためファイルサイズに依存しない）。上限 16 MiB、超過は警告スキップ。BMP / GIF は EXIF / XMP を取得しない。IPTC（JPEG APP13 / TIFF タグ 33723・34377 / PNG の `Raw profile type iptc`）は JPEG XL の標準メタデータとして保持できないため、検出時は `note:` を出してスキップする（JPEG 可逆トランスコード時は libjxl が保持するものを除く）。
   - メタデータは `WICDecodeMetadataCacheOnDemand` で読み、壊れた EXIF / XMP があっても画素のデコードは成功させる。メタデータの警告は `warnings` として `main.cc` に返し、`note: <file>: ...` として出力・ログ記録する。
4. **出力名の決定**
   - `temp_suffixes`（既定 `_DxO` / `_openWith`、ini で変更可）に一致する接尾辞を除去し、`元名 + suffix（既定 _jxl） + .jxl` を生成。`元名.ARW_DxO` のように元の拡張子が残る場合も除去。
   - 出力先は入力と同じフォルダ、または `outdir`。
   - 出力候補が入力と同一ファイル（フルパス正規化＋ボリュームシリアル／ファイル ID で判定）になる場合は `_jxl` を付けて回避。
5. **エンコード（`encode.cc`、libjxl 公開 C API）**
   - `JxlEncoderCreate` → スレッドランナー設定 → `JxlEncoderFrameSettingsCreate`。
   - **スレッド**: `JxlThreadParallelRunnerCreate(NULL, workers)` + `JxlEncoderSetParallelRunner`。`threads=0` は `JxlThreadParallelRunnerDefaultNumWorkerThreads()`、上限 256。ランナーはエンコーダより長く生存させる（宣言順で制御）。
   - **フレーム設定**:
     - `JXL_ENC_FRAME_SETTING_EFFORT` = `effort`（1〜10）
     - `progressive=true`: `JXL_ENC_FRAME_SETTING_PROGRESSIVE_AC=1`、`JXL_ENC_FRAME_SETTING_PROGRESSIVE_DC=1`（cjxl `-p` 相当）。ロスレス時はさらに `JXL_ENC_FRAME_SETTING_RESPONSIVE=1`（modular の progressive/Squeeze）
     - `JxlEncoderSetFrameDistance(fs, EffectiveDistance(opt))`（`quality` は `JxlEncoderDistanceFromQuality()` で変換）
     - ロスレス（`lossless` / `quality>=100` / `distance<=0`）なら `JxlEncoderSetFrameLossless(fs, TRUE)` と距離 0
   - **コンテナ**: `have_exif || have_xmp` のとき `JxlEncoderUseContainer(TRUE)`。どちらも無ければ raw codestream。
   - **基本情報**（`JxlEncoderInitBasicInfo` → `JxlEncoderSetBasicInfo`）:
     - `xsize` / `ysize`、`bits_per_sample` = 出力ビット深度（下記）、`exponent_bits_per_sample=0`、`num_color_channels` = 1 or 3、`num_extra_channels=0`、`alpha_bits=0`
     - 出力ビット深度: ロスレス時は入力深度（8bit 入力→8、16bit 入力→16）。非可逆時は `lossy_bits` に従い、既定の 8 は 16bit 入力でも 8bit 出力、`10`/`12`/`16` は 16bit 入力のみその深度で出力（8bit 入力は常に 8bit）。Windows 11 の WIC JPEG XL コーデックが 8bit 超の SDR JXL を half float にデコードしてフォトで色が崩れるため、非可逆の既定を 8bit にしている
     - `uses_original_profile` = ロスレス時 true、損失あり時 false（XYB / VarDCT、cjxl と同じ）
     - `orientation` = 元 EXIF の Orientation タグ（1〜8、無ければ 1）。WIC は回転しないため画素と整合する
   - **色エンコーディング**:
     - ICC が `IsIccCompatible()`（サイズ 128〜kMaxIccBytes、`acsp`、RGB 画像には `RGB `、グレー画像には `GRAY`）なら `JxlEncoderSetICCProfile()`。4 MiB 超なら codestream level 10 を設定。
     - それ以外は `JxlColorEncodingSetToSRGB()`（グレー／RGB）を `JxlEncoderSetColorEncoding()` で明示。
   - **メタデータボックス**:
     - **EXIF**: `img.exif`（`Exif\0\0` + TIFF）を検証し、先頭 4 バイトを 0（TIFF ヘッダオフセット）にした `[0,0,0,0] + TIFF` を `JxlEncoderAddBox("Exif", ..., compress=FALSE)` で追加（libjxl 公式エンコーダと同じ形式）。
     - **XMP**: `opt.keep_xmp && !img.xmp.empty() && img.xmp.size() <= kMaxXmpBytes` のとき、XMP パケットをそのまま `JxlEncoderAddBox("xml ", ..., compress=FALSE)` で追加（上限超過は警告スキップ）。
     - ボックスを使う場合は `JxlEncoderUseBoxes()`、追加後に `JxlEncoderCloseBoxes()`。
   - **画素**: `JxlPixelFormat`（`num_channels` = 1/3、入力データ型は元画像の深度に従い `JXL_TYPE_UINT8` / `JXL_TYPE_UINT16`、`JXL_NATIVE_ENDIAN`）で `JxlEncoderAddImageFrame()`。出力ビット深度が 8bit でも 16bit 入力は `JXL_TYPE_UINT16` のまま渡す（libjxl は基本情報のビット深度と入力データ型が異なることを許可しており、エンコード内部では 16bit 精度が使われる）。
   - 8bit 超出力（`lossy_bits=10`/`12`/`16` の非可逆、または 16bit 入力のロスレス）では `warnings` に Windows 11 フォト／エクスプローラの WIC デコーダで誤表示される旨の `note:` を追加する。
   - `JxlEncoderCloseInput()` → `JxlEncoderProcessOutput()` を 64 KiB バッファで `JXL_ENC_SUCCESS` まで繰り返し、出力ベクタに連結。
   - **JPEG トランスコード**（`EncodeJxlFromJpeg`）: `JxlEncoderUseContainer(TRUE)`、`JxlEncoderStoreJPEGMetadata(TRUE)`、`JxlEncoderAddJPEGFrame()`、`JxlEncoderCloseInput()` → `ProcessOutput()`。EXIF / XMP / ICC などのメタデータは libjxl が JPEG から引き継ぐ（`keep_exif`・`keep_icc`・`keep_xmp` がすべて true であることが前提）。`effort` のみ設定。
6. **書き込みと後片付け（`ProcessFile`）**
   - 出力先フォルダが無ければ作成。GUID ベースのランダムな一時名を `CREATE_NEW` で作成し、書き込み・`FlushFileBuffers` 後に `MoveFileExW` で本番ファイルへ移動（原子的置き換え）。
   - `MoveFileExW` がアクセス拒否／共有違反／ロック違反で失敗した場合は 60ms 間隔で最大 4 回試行する（最大約 180ms。ウイルス対策・インデクサ・同期クライアント等の一時ロック対策）。
   - `overwrite=false` の場合は置換なしで移動し、`ERROR_ALREADY_EXISTS`（および既存ファイルがロックされていて置換できない場合）は `-1`, `-2` … とリトライ。10000 個尽きたらエラー。
   - `overwrite=true` でも、移動先の既存ファイルが他プロセスに開かれている・読み取り専用などで置き換えられない場合（対象ファイルが存在し、エラーがアクセス拒否／共有違反／ロック違反）は `WriteResult::kBusy` を返し、`ProcessFile` が `-1`, `-2` … の別名で保存して `note: <既存名> could not be replaced ...; saved as <別名>` を出力する。既存ファイルは変更しない。
   - 入力が中間ファイル（`temp_suffixes` 一致）で `delete_temp=true`、かつ入出力が同一ファイルでない場合に限り、書き込み成功後に元ファイルを削除。
   - 1 ファイルごとに「入力 → 出力、解像度、元形式、画質設定（または JPEG lossless transcode）、effort、progressive、サイズ、bpp、ICC/EXIF/XMP の有無（実際に埋め込まれたかの判定）、処理時間、temp removed」を出力。起動ヘッダーには `lossy_bits`（8/10/12/16）も表示する。
   - `jobs`（既定 0 = 自動、1 = 逐次、`--jobs N` で上書き）が 2 以上の場合、入力をワーカーへ配分して並列処理する。自動時は最大 4 ジョブ。各ワーカーは COM と WIC ファクトリを個別に初期化する。`threads=0` のときは 1 ファイルあたりの libjxl ワーカー数を「最大 1（論理 CPU 数 ÷ jobs）」に分割し、`threads` 明示時はその値を 1 ファイルあたりに使う。出力名の決定と `OutputReservations` への予約は 1 つのミューテックスで直列化し、実際のファイル書き込みは並列に実行する。
7. **エラー時の動作**
   - 複数ファイルは 1 つ失敗しても残りを続行し、1 つでも失敗があれば終了コード 1（引数エラーは 2、成功は 0）。
   - ファイル処理ごと・`wWinMain` 全体で例外を捕捉し、異常終了しない。

## 安全性・堅牢性の設計

| 項目 | 内容 |
|---|---|
| 入出力の同一判定 | `GetFullPathNameW` による正規化比較に加え、既存ファイルは `GetFileInformationByHandle` のボリュームシリアル＋ファイル ID で比較（ハードリンク・シンボリックリンク・`.` や相対パスの別表記に対応） |
| 上書き | `--no-overwrite` は置換なし移動＋連番リトライ。`overwrite=true` でも入出力が同一ファイルになる場合は出力名を変える。同じ実行に含まれる他の入力や、それ以前に生成した出力とは衝突させず、常に `-1`, `-2` … へ退避する。既存出力がロック／読み取り専用で置換できない場合は一時ロック用のリトライ後に `-1`, `-2` … の別名で保存する |
| 一時ファイル | GUID ベースのランダム名を `CREATE_NEW` で作成（予測可能な名前・既存ファイルの切り詰めを回避） |
| パス検証 | `suffix` にパス区切りや不正なファイル名文字を許可しない |
| サイズ上限 | 画素バッファ 2GiB（pljpegli 由来）、JPEG トランスコード入力 512MiB、ICC は 128 バイト以上・約 16MB 以下＋`acsp`検証＋色空間シグネチャとチャンネル数の一致を確認、XMP は 16 MiB 以下（読み込み・`xml ` ボックス共通、超過は警告スキップ）、TIFF の直接 EXIF 抽出は 16 MiB 以下（上限超過時は MakerNote → UserComment などの順で省略）、Exif ボックスは 4 バイトオフセット＋TIFF ヘッダーに加えて IFD0 の範囲と次 IFD ポインターまで検証、PNG eXIf は 16 MiB まで |
| メタデータ形式 | PNG iTXt はキーワード・圧縮フラグ・圧縮方式・言語タグ・翻訳キーワード・本文を境界チェック付きで解析。TIFF タグ 700 は WIC の複数型とクラシック TIFF 直接解析（LE/BE、シーク読み出し）の両経路。BMP/GIF は EXIF/XMP を取得しない |
| メタデータ読み込み | JPEG/PNG の EXIF スキャンはファイル先頭 64MB まで。WIC の PROPVARIANT は null・巨大配列をガード |
| Orientation 読み取り | EXIF の IFD0 を境界チェック付きで走査（リトル／ビッグエンディアン対応、不正値は 1 にフォールバック） |
| 例外安全 | `std::bad_alloc` やファイルシステム例外を捕捉してエラー報告 |
| 入力形式 | マジックバイトで形式を判定し、WIC のデコーダでデコード。RAW/DNG は非対応 |
| libjxl エラー | `JxlEncoderGetError()` のエラー種別をメッセージに含める。`auto` の JPEG トランスコード失敗のみ画素パスへフォールバック |

## 各 exe の構成・リンク

| コンポーネント | ライセンス | `pljxl.exe` | `jxlprobe.exe`（テスト専用） |
|---|---|---|---|
| libjxl（固定コミット 191cf7e1、v0.13.0 以降の修正を含む） | BSD-3-Clause ＋ PATENTS | ✓ | ✓ |
| Highway | Apache-2.0 または BSD-3-Clause | ✓ | ✓ |
| Brotli | MIT | ✓（enc / dec / common） | ✓（enc / dec / common） |
| skcms | BSD-3-Clause | ✓（jxl_cms に内包） | ✓（jxl_cms に内包） |
| lcms2 | MIT | – | – |
| sjpeg | Apache-2.0 | – | – |
| libpng / zlib | PNG License v2 / zlib | – | – |
| libjpeg-turbo | IJG ほか | – | – |
| googletest / testdata | BSD-3-Clause ほか | – | – |

- `pljxl.exe` は libjxl（`jxl` / `jxl_cms` / `jxl_threads`）、Highway、Brotli、skcms、および Windows 標準の WIC／システム DLL のみに依存。
- すべて x64・静的リンク（`/MT`）。`jxlprobe.exe` はテスト用で配布物には含めない。
- ライセンス全文は `dist\licenses\` と `THIRD_PARTY_NOTICES.md` を参照。
- JPEG 可逆トランスコード（`JxlEncoderAddJPEGFrame`）は libjxl 本体に含まれるため、libjpeg-turbo は不要。

## libjxl サブモジュールとパス除去

- `libjxl\` は `libjxl/libjxl` を `191cf7e134add38459a460624ddb5fe7a16a176c`（v0.13.0 以降の main 修正を含む、2026-12-16）で固定した git サブモジュール。ソースはリポジトリに含めず、`build.ps1` が必要なサブモジュール（`third_party/highway`、`third_party/brotli`、`third_party/skcms`）だけを `--depth 1` で取得する。
- ビルド時は `pljxl\trim_paths.cmake` を `CMAKE_PROJECT_INCLUDE` で libjxl と pljxl の全 CMake 構成に注入し、MSVC の `/d1trimfile:<リポジトリルート>` を適用する。これにより `__FILE__` にビルド環境の絶対パスが残らない。
- `tests\make_testdata.py` は合成画像・合成 ICC・合成 EXIF（GPS 含む）・合成 XMP を生成し、外部の著作物に依存しない。JPEG には SOI 直後に APP1 XMP を挿入し、PNG には iTXt（`XML:com.adobe.xmp`）を挿入、TIFF には extratag 700 を付与する。BMP / GIF の小画像も生成する。
- `tests\jxl_probe.c` は libjxl の公開デコーダ API（`JxlDecoderGetColorAsICCProfile(..., JXL_COLOR_PROFILE_TARGET_ORIGINAL, ...)`、ボックス API、`JxlDecoderSetKeepOrientation`）で `.jxl` を検査するテスト専用ツール。`Exif` と `xml ` の両ボックスを取得し、`--icc` / `--exif` / `--xmp` で内容をファイルへ書き出せる。
