# 使い方

`pljxl.exe` は、DxO PhotoLab 9 の「アプリケーションへエクスポート」から渡された画像を libjxl（JPEG XL）で `.jxl` に変換するツールです。TIFF（8/16bit）・PNG（8/16bit）・JPEG・BMP・GIF を Windows 標準の WIC で読み、ICC プロファイル・EXIF・XMP を保持したままエンコードします。JPEG 入力は既定で可逆トランスコードします。

## なぜ `pljxl.exe` が必要か

- 本家 `cjxl.exe` は TIFF を読めません（PNG/JPEG/PNM/EXR などが対象）。
- PhotoLab の「アプリケーションへエクスポート」は、編集結果を中間ファイル（**TIFF 8/16bit**、JPEG など）として元画像の隣に書き出し、そのパスを引用符付きで外部アプリに渡します。PhotoLab 9 では中間ファイル名は **`元名_DxO.tif`** です（一部のバージョン・経路では `元名_openWith.tif`）。
- 画質を最優先するなら PhotoLab からは **16bit TIFF** を渡すのが最適ですが、`cjxl.exe` では読めないため、WIC でデコードして libjxl に直接渡す `pljxl.exe` を用意しました。
  - 16bit 入力は 16bit のまま libjxl に渡します（8bit に丸めません）。
  - 非可逆（既定 `distance=1.0`）の JXL 出力は **8bit** です。Windows 11 のフォト／エクスプローラが使う WIC の JPEG XL デコーダは 8bit 超の JXL を half float としてデコードして色を誤表示するため、16bit 入力でも 8bit の JXL にして回避します（エンコードには 16bit の画素がそのまま渡ります）。10/12/16bit の非可逆出力が必要な場合は `--lossy-bits 10|12|16`（または ini の `lossy_bits=10|12|16`）を指定します。16bit 入力のみ有効で、8bit 入力は常に 8bit 出力です。
  - ロスレスモード（`--lossless` / `lossless=true`）は 16bit を完全可逆で保存し、ICC もバイト単位で保持します（16bit 出力のため Windows のフォトでは正しく表示されません。libjxl 系ビューアを使用してください）。
  - 損失ありモード（既定 `distance=1.0`）は libjxl の XYB（VarDCT）で視覚的にロスレスな圧縮を行います。
  - ICC プロファイルは色変換せずそのまま扱います（sRGB / Adobe RGB / Display P3 / ProPhoto など何でも可）。
  - EXIF（カメラ・レンズ・露出・撮影日時・著作権・GPS など）を保持します。
  - XMP（TIFF タグ 700 / PNG の iTXt（非圧縮・zlib 圧縮）/ JPEG の標準 APP1 XMP）を `xml ` ボックスとして保持します。
  - PhotoLab が渡す `"パス"` 形式の引数（スペースや日本語を含むパス、複数ファイル）に対応します。

## DxO PhotoLab 9 での設定手順

1. Releases の zip を展開するか `build.ps1` で `dist` フォルダを作成し、任意の場所に置きます（例: `C:\Tools\jxl\`）。`pljxl.exe` と `pljxl.ini` は同じフォルダに置いたままにしてください。
2. PhotoLab 9 を起動します。
3. 画像を選択し、メニュー **「画像」→「エクスポート」→「アプリケーション…」**（英語 UI: **Image → Export to → Application…**）を選びます（右クリック → エクスポート → アプリケーション… でも可）。
4. 「Export to Application」ダイアログで **「参照 / Browse」** をクリックし、`pljxl.exe` を選択します。
5. エクスポート設定を行います。
   - **形式（Format）: TIFF**（または PNG）
   - **ビット深度: 16 ビット** を推奨（8 ビットでも動作します）
   - **圧縮**: 「なし」「ZIP（Deflate）」「LZW」のいずれも WIC で読めます（PackBits も可）。お好みで。
   - **カラープロファイル**: 埋め込む設定にしてください（sRGB / Adobe RGB / 作業用プロファイルなど。pljxl は変換せずそのまま保持します）。
   - **メタデータ**: EXIF を含める設定にしてください。
   - 解像度・リサイズ・ウォーターマークなどはお好みで。
6. 「エクスポート」を実行します。
   - PhotoLab が元画像と同じフォルダに `元名_DxO.tif` を作成します。
   - 続けて `pljxl.exe` が起動し、同じフォルダに `元名_jxl.jxl` を生成します。
   - 正常終了後、中間ファイル `元名_DxO.tif` は自動削除されます。
   - 例: `NZ6_1222.ARW` → `NZ6_1222_DxO.tif` → **`NZ6_1222_jxl.jxl`**
7. 出力された `.jxl` は JPEG XL 対応のビューア・ソフトウェアで閲覧・共有できます。

### 注意点

- 進捗表示は実行環境によって切り替わります（不要な場合は `--no-progress` または `pljxl.ini` の `progress=false`、`--quiet` で無効化）。
  - ターミナルから 2 つ以上のファイルをまとめて処理したとき: コンソールに `[##########----------]  50% ( 5/10)` のようなファイル単位の進捗バーを 1 行で更新表示（リダイレクト時は表示されません）。
  - PhotoLab から起動されたとき（コンソールなし）: 小さな最前面の進捗ウィンドウ（タイトル `pljxl <version>`）を表示し、全ファイル完了で自動的に閉じます。1 ファイルだけの場合も表示され、処理中はアニメーションする不定形バーになります。標準出力・標準エラーがパイプやファイルへリダイレクトされている場合（CI など）は表示されません。
- 形式に **JPEG** を選んだ場合、既定（`jpeg_transcode=auto`）では **可逆トランスコード** されます。元の JPEG の画質を一切劣化させず、JPEG ビットストリームを完全に再構成できる形で `.jxl` に格納します（ファイルサイズは通常 2〜3 割程度小さくなります）。`distance` / `quality` / `lossless` / `effort` は JPEG トランスコード時は画質に影響しません。
  - JPEG を画素として再エンコードして lossy JXL にしたい場合は `jpeg_transcode=off`（または `--jpeg-transcode off`）にしてください。この場合は WIC で JPEG をデコードしてからエンコードします。
  - `--no-exif`・`--no-icc`・`--no-xmp` を付けた場合、可逆トランスコードではメタデータを落とせないため、`auto` は自動的に画素エンコードへ切り替わります（`on` はエラー）。元の JPEG に該当メタデータが無くても同じ動作になります。
  - CMYK JPEG など可逆トランスコードできない JPEG は、`auto` では警告を出して WIC 画素エンコードへフォールバックします（`on` はエラー）。
- 形式に **DNG** や「元ファイル（未処理）」を選ぶと、pljxl は読めずエラーメッセージを表示します（WIC が RAW/DNG を解釈できないため）。TIFF / PNG / JPEG を選んでください。
- 中間ファイルは元画像の隣に作られるため、書き込み権限のあるフォルダで使用してください。
- 出力ファイル名を `元名.jxl` にしたい場合は `pljxl.ini` の `suffix=` を空にしてください（既存の同名ファイルを上書きする可能性があるので注意）。
- `overwrite=true`（既定）でも、既存の出力ファイルが別のアプリで開かれている・読み取り専用になっているなどで置き換えられない場合は、エラーにせず `-1`, `-2` … を付けた別名（例: `NZ6_0018_jxl-1.jxl`）で保存し、`note:` をログに出します。既存ファイルはそのまま残ります。不要な別名ファイルが増えないよう、出力ファイルを開いたままにせず、再エクスポート前に確認してください。
- 中間ファイルを残したい場合は `delete_temp=false` にしてください。
- **`delete_temp=true`（既定）は `temp_suffixes` に一致するファイルを削除します。** 通常の写真ファイルでも、名前が `_DxO` / `_openWith`、または ini や `--temp-suffix` で追加した接尾辞で終わっていると中間ファイルとみなされ、エンコード成功後に削除されます。心当たりがある場合は `delete_temp=false` または `--keep-temp` を使用してください。
- 出力先を分けたい場合は `outdir=D:\Export\JXL` のように指定してください。
- ログ `%LOCALAPPDATA%\pljxl\pljxl.log` には処理したファイルのフルパスが記録されます（ローカル専用）。
- アルファチャンネル付きの PNG/TIFF は、アルファを合成せずに破棄して RGB としてエンコードします。
- エラー時、PhotoLab から起動された場合（コンソールなし）はメッセージボックスを表示し、`%LOCALAPPDATA%\pljxl\pljxl.log` に記録します。
- このツールは PhotoLab 本体・設定・カタログには一切書き込みません。PhotoLab への登録は上記ダイアログの「参照」で exe を選ぶだけです。

### フォーマットごとのメタデータ対応

| 入力形式 | ICC | EXIF | XMP |
|---|---|---|---|
| **TIFF**（8/16bit、先頭フレーム） | WIC のカラープロファイル（空なら WIC 経由でタグ 34675） | クラシック TIFF の IFD を直接解析して APP1 を構築（IFD0 の未知タグ・Rating、ExifIFD / GPS / Interop、MakerNote を保持。画像構造タグと IFD1 サムネイルは除く。BigTIFF・解析失敗時は WIC 再構築。16 MiB 超は MakerNote などから省略して `note:`） | タグ 700（WIC、取れなければクラシック TIFF の IFD0 を直接解析。リトル／ビッグ両対応） |
| **PNG**（8/16bit） | WIC（空なら WIC 経由で iCCP） | `eXIf` チャンク（16 MiB まで） | `iTXt` / `tEXt` / `zTXt` の `XML:com.adobe.xmp`（非圧縮・zlib 圧縮。壊れた圧縮や展開後の上限超過は警告してスキップ） |
| **JPEG** | WIC（APP2） | APP1 `Exif\0\0`（最初の 1 つ） | APP1 標準 XMP（最初の 1 つ）。Extended XMP は警告を出して無視 |
| **BMP** | WIC が返す場合のみ（V5 埋め込みプロファイル） | なし | なし |
| **GIF** | WIC が返す場合のみ（通常なし） | なし | なし（XMP DataXMP 拡張は非対応） |

- 出力は、EXIF を `Exif` ボックス（4 バイトの TIFF オフセット＋TIFF）、XMP を `xml ` ボックス（XMP パケットそのまま、非圧縮、16 MiB まで）に格納します。どちらかがあればコンテナ形式、どちらも無ければ raw codestream です。
- IPTC / JUMBF / JPEG コメント / PNG テキストチャンクは保持しません（JPEG 可逆トランスコード時は libjxl が保持するものを除く）。
- 壊れた・巨大なメタデータは警告（`note:`）を出してスキップし、画像本体のエンコードは続行します。

### JPEG XL の表示について

- JPEG XL（`.jxl`）は Windows 標準の「フォト」では表示できない場合があります。閲覧には JPEG XL 対応のビューアや拡張機能（JPEG XL 対応ブラウザ、IrfanView プラグイン、Adobe 系アプリ、各種対応ソフトウェアなど）を使用してください。
- **Windows 11 のフォト／エクスプローラは 8bit 超の JXL を正しく表示できません。** Microsoft の JPEG XL Image Extension（WIC コーデック、1.2.73.0 で確認）は 10/12/16bit の SDR JXL をすべて half float にデコードするため、読み込み完了後に色が淡くなる・暗くなるなどの誤表示が起きます。pljxl は非可逆出力を既定で 8bit にするのでフォトでも正しく表示されます。`--lossy-bits 10|12|16` や `--lossless` の 8bit 超出力は Firefox など libjxl を直接使うビューアで閲覧してください。
- 出力はコンテナ形式（メタデータボックスあり）または raw codestream（EXIF なしの場合）です。どちらも標準の `.jxl` ファイルとして扱えます。

## コマンドラインでの使い方

```powershell
# 既定設定でエンコード（photo.tif -> photo_jxl.jxl、損失あり distance 1.0）
.\dist\pljxl.exe photo.tif

# 完全可逆（16bit 保持、modular、ICC もバイト単位で保持）
.\dist\pljxl.exe --lossless photo.tif

# 16bit 入力から 10/12/16bit の非可逆 JXL を出力（libjxl 系ビューア向け）
.\dist\pljxl.exe --lossy-bits 16 photo.tif

# 出力先と接尾辞を指定、quality 92、effort 8、progressive
.\dist\pljxl.exe -o D:\Export --suffix "" -q 92 -e 8 -p photo.tif

# PhotoLab 9 の中間ファイルを想定（NZ6_1222_DxO.tif -> NZ6_1222_jxl.jxl、中間ファイル削除）
.\dist\pljxl.exe NZ6_1222_DxO.tif

# 旧形式の中間ファイル名（IMG_0001_openWith.tif -> IMG_0001_jxl.jxl）も同様
.\dist\pljxl.exe IMG_0001_openWith.tif

# JPEG を可逆トランスコード（既定 auto。元の JPEG が完全再構成可能）
.\dist\pljxl.exe photo.jpg

# JPEG を画素として再エンコード（quality 90、lossy JXL）
.\dist\pljxl.exe --jpeg-transcode off -q 90 photo.jpg

# 中間ファイルを残す / EXIF・ICC・XMP を入れない / 上書きしない
.\dist\pljxl.exe --keep-temp --no-exif --no-icc --no-xmp --no-overwrite photo.tif

# ヘルプ・バージョン
.\dist\pljxl.exe --help
.\dist\pljxl.exe --version
```

### オプション一覧

| オプション | 説明 |
|---|---|
| `-d, --distance D` | Butteraugli 距離 0〜25（小さいほど高画質、既定 1.0）。0 はロスレス扱い |
| `-q, --quality N` | 画質 1〜100（距離に変換。90 は距離 1.0 相当、100 はロスレス扱い） |
| `--lossless` | 完全可逆（modular モード、16bit 保持、ロスレス時は ICC もバイト単位で保持）。`lossy_bits` は無視され、入力のビット深度を保持 |
| `--lossy-bits N` | 非可逆時の出力ビット深度: `8`（既定）、`10`、`12`、`16`。`10`/`12`/`16` は 16bit 入力にのみ有効（8bit 入力は常に 8bit）。8bit 超出力は Windows 11 フォト／エクスプローラで誤表示されるため `note:` を出す。`8` でもエンコーダには 16bit 入力の画素をそのまま渡す |
| `-e, --effort N` | エンコーダの努力レベル 1〜10（既定 5）。一般に高いほど低速になるが、高めの effort では画質とファイルサイズが増える傾向がある |
| `-p, --progressive` / `--no-progressive` | プログレッシブ／レスポンシブデコードを有効化（既定オフ）。`cjxl -p` 相当（VarDCT ではプログレッシブ AC/DC、ロスレス modular では responsive/Squeeze を有効化） |
| `-j, --threads N` | ワーカースレッド数。0 = 自動（既定）、1 = 単一スレッド |
| `--no-exif` / `--no-icc` / `--no-xmp` | EXIF / ICC / XMP を埋め込まない |
| `--jpeg-transcode MODE` | JPEG 入力の扱い: `auto`（既定） / `on` / `off`。`auto`/`on` は可逆トランスコード（EXIF・ICC・XMP をすべて保持する場合のみ）、`off` は WIC 画素デコード＋画質設定でエンコード |
| `-o, --out DIR` | 出力先ディレクトリ（既定: 入力と同じフォルダ） |
| `--suffix STR` | 出力名に付ける接尾辞（既定 `_jxl`）。パス区切りや不正なファイル名文字は指定不可 |
| `--temp-suffix STR` | 中間ファイル接尾辞を追加（複数回指定可） |
| `--overwrite` / `--no-overwrite` | 既存出力を上書き（既定）／連番 `-1`, `-2` … を付ける |
| `--delete-temp` / `--keep-temp` | 中間ファイルを削除（既定）／残す |
| `--config PATH` | 既定の `pljxl.ini` の代わりに指定ファイルを読む |
| `--quiet` / `--verbose` | 出力を抑制／詳細表示（`--quiet` では進捗バーも出さない） |
| `--no-gui` | エラー時もメッセージボックスを出さない |
| `--no-progress` | 進捗バー／進捗ウィンドウを表示しない（ini の `progress=false` と同じ。`--quiet` でも無効） |
| `--jobs N` | 同時に処理する入力ファイル数（既定 `0` = 自動、`1` = 逐次） |
| `-h, --help` / `--version` | ヘルプ／バージョン表示 |

- `-d` / `-q` / `--lossless` を複数指定した場合、**最後に指定したもの**が有効になります。
- `-q 100` または `-d 0` は `--lossless` と同じく完全可逆になります。
- 終了コード: `0` 成功、`1` 処理エラー、`2` 引数・設定エラー。

### 中間ファイル接尾辞のカスタマイズ（互換性）

PhotoLab が将来別の接尾辞（例: `_NewSuffix`）を使うようになった場合でも、再ビルドせずに `pljxl.ini` だけで対応できます。

```ini
# 既定値 "_DxO, _openWith" を置き換える（カンマ・セミコロン・空白区切り）
temp_suffixes=_DxO, _openWith, _NewSuffix
```

- 照合は大文字小文字を区別せず、ファイル名（拡張子を除いた部分）の末尾で行います。`_NewSuffix_openWith` のように入れ子になっていても順に除去されます。
- `temp_suffixes` に一致するファイルは中間ファイルとして扱われ、出力名から接尾辞が除かれ、`delete_temp=true` なら正常エンコード後に削除されます。
- コマンドラインから追加する場合は `--temp-suffix _NewSuffix` を使います（ini の一覧に追記されます。複数回指定可）。

## pljpegli との違い

| 項目 | pljpegli | pljxl |
|---|---|---|
| 出力形式 | JPEG（`.jpg`） | JPEG XL（`.jxl`） |
| ライブラリ | jpegli | libjxl |
| 既定画質 | `distance=1.0`（クロマ 444、プログレッシブ 2） | `distance=1.0`（effort 5） |
| ロスレス | なし | `--lossless`（16bit 可逆、modular） |
| クロマサブサンプリング | `--chroma` | なし（JXL に概念なし） |
| プログレッシブ | `-p N`（0〜2） | `-p` / `--no-progressive`（真偽値） |
| JPEG 入力 | WIC デコード後に再エンコード | 既定で可逆トランスコード（`--jpeg-transcode` で変更） |
| スレッド | 常に単一 | `--threads` で指定可（既定は自動） |
| ICC の扱い | バイト単位で埋め込み | ロスレス時はバイト単位、損失あり時は libjxl が色情報を正規化して保持 |
| 出力ビット深度 | 常に 8bit | 非可逆は既定 8bit（`--lossy-bits 10|12|16` で 16bit 入力のみ 10/12/16bit）、ロスレスは入力深度を保持 |
| XMP の出力先 | JPEG APP1（65,504 バイトまで） | JXL `xml ` ボックス（16 MiB まで） |
| その他 | 同じ命名・中間ファイル処理・EXIF・XMP 読み取り・ログ・エラー処理 | ← 共通 |

## トラブルシューティング

- **PhotoLab でエクスポートしても何も起きない / エラーが出る**: `%LOCALAPPDATA%\pljxl\pljxl.log` を確認してください。PhotoLab から起動された場合はエラー時にメッセージボックスも表示されます。
- **「cannot decode image」と出る**: エクスポート形式が DNG・RAW・「元ファイル（未処理）」になっていないか確認し、TIFF / PNG / JPEG に変更してください。
- **「libjxl encoding failed」と出る**: まれに壊れた ICC プロファイルなどが原因になることがあります。`--no-icc` を試してください。
- **JPEG を指定したのに画質オプションが効かない**: 既定の `jpeg_transcode=auto` は JPEG を可逆トランスコードするため、`distance` / `quality` は使われません。画素として再エンコードするには `--jpeg-transcode off` を指定してください。
- **`--jpeg-transcode on` でエラーになる**: その JPEG は可逆トランスコードできない形式（CMYK や特殊な可逆 JPEG など）か、`--no-exif` / `--no-icc` / `--no-xmp` と併用されています。`auto` または `off` を使用してください。
- **出力が元画像と同じフォルダに出て困る**: `pljxl.ini` の `outdir=` に出力先フォルダを指定してください。
- **既存の `_jxl.jxl` を上書きしたくない**: `overwrite=false` にしてください。
- **中間の `_DxO.tif` を残したい**: `delete_temp=false` にしてください。
- **ICC プロファイルが出力に入らない**: PhotoLab のエクスポート設定でカラープロファイルを埋め込むようにしてください（ログの `ICC no` は ICC が入っていないことを示します）。グレースケール画像に RGB 用 ICC が付いている場合は libjxl の制約により埋め込めず、グレーの sRGB として扱います。
- **ロスレスで progressive を有効にするとファイルが大きい**: `--lossless -p` は Squeeze 変換によるプログレッシブ保存のため、非プログレッシブのロスレスよりファイルサイズが大きくなります。サイズ優先なら `-p` を付けないでください。
- **XMP が出力に含まれない**: ログに `note:` が出ていないか確認してください。Extended XMP、16 MiB 超の XMP、壊れた圧縮テキスト（iTXt / zTXt）は警告してスキップします。BMP / GIF 入力には XMP がありません。また `--no-xmp` や `keep_xmp=false` が指定されていないか確認してください。
- **Windows 11 の「フォト」で 8bit 超 JXL の色が淡い／暗い**: Microsoft の WIC JPEG XL コーデックが 10/12/16bit の SDR JXL をすべて half float にデコードする既知の問題です（Firefox など libjxl 系ビューアでは正常）。非可逆は既定の 8bit 出力にすれば正しく表示されます。`--lossy-bits 10|12|16` や `--lossless` の 8bit 超 JXL はフォトでは正しく表示できないため、libjxl 系ビューアで閲覧してください。
- **Windows の「フォト」で表示できない**: JPEG XL 非対応のビューアです。JPEG XL 対応のビューアや拡張機能を使用してください。
