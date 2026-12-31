# 設定（`pljxl.ini`）

`pljxl.exe` と同じフォルダの `pljxl.ini` を読み込みます。`#` / `;` で始まる行はコメントです。PhotoLab はオプションなしで exe を起動するため、この ini が設定の本体になります。コマンドライン引数は ini より優先されます。

## 設定項目

| キー | 既定値 | 説明 |
|---|---|---|
| `lossless` | `false` | `true` で完全可逆（modular モード、16bit 保持）。`quality` / `distance` より優先。CLI では `--lossless`、`-q`、`-d` の最後の指定が有効。 |
| `quality` | （未設定） | 画質 1〜100。`JxlEncoderDistanceFromQuality()` で距離に変換。90 は距離 1.0 相当、100 はロスレス扱い。`lossless=true` でない場合、`distance` より優先。 |
| `distance` | `1.0` | Butteraugli 距離 0〜25。小さいほど高画質。1.0 = 視覚的にロスレス。0 はロスレス扱い。 |
| `lossy_bits` | `8` | 非可逆エンコード時の JXL 出力ビット深度（`8`、`10`、`12`、`16`）。`8` は 16bit 入力でも 8bit JXL を出力する（エンコーダには 16bit の画素をそのまま渡す）。Windows 11 のフォト／エクスプローラの WIC デコーダが 8bit 超の JXL を誤表示する問題を回避するための既定値。`10`/`12`/`16` は 16bit 入力のみ指定した深度の非可逆 JXL を出力する（8bit 入力は常に 8bit）。ロスレス時は無視され、入力のビット深度を保持する。 |
| `effort` | `5` | エンコーダの努力レベル 1〜10（1=lightning … 7=squirrel … 10=glacier）。既定の 5 は速度と圧縮率のバランスを優先した値（libjxl 自体の既定は 7）。一般に高いほど低速になるが、高めの effort では同じ distance でも画質とファイルサイズが増える傾向がある。 |
| `progressive` | `false` | プログレッシブ／レスポンシブデコードを有効化（`cjxl -p` 相当）。VarDCT ではプログレッシブ AC と DC を有効化。ロスレス（modular）では responsive/Squeeze を有効化し、ビット完全性は保ったまま段階的デコード可能になるが、ファイルサイズは大きくなる。 |
| `threads` | `0` | ワーカースレッド数。`0` = 自動（libjxl の既定ワーカー数）。`1` で単一スレッド。上限 256。 |
| `keep_exif` | `true` | 元画像の EXIF を JPEG XL の Exif ボックスとして埋め込む。TIFF はクラシック TIFF の IFD を直接解析し、IFD0 の未知タグ・Rating、ExifIFD / GPS / Interop の全タグ、MakerNote のバイト列を保持する（画像構造タグと IFD1 サムネイルは除く）。BigTIFF・解析失敗時は WIC 再構築にフォールバックして `note:` を出し、16 MiB 超過時は MakerNote など大きなタグから省略して `note:` を出す。EXIF の Orientation は codestream の orientation にも反映。 |
| `keep_icc` | `true` | 元画像の ICC プロファイルを埋め込む（色変換はしない）。ロスレス時はバイト単位で保持。損失あり時は libjxl が色情報を内部表現で保持するため、デコーダが返す ICC は元ファイルとバイト同一にはならない。RGB 画像には RGB プロファイル、グレー画像には GRAY プロファイルのみ対応（非対応プロファイルは無視して sRGB 扱い）。 |
| `keep_xmp` | `true` | 元画像の XMP を JPEG XL の `xml ` ボックスとして埋め込む（XMP パケットをそのまま、非圧縮、16 MiB まで）。取得元は TIFF タグ 700、PNG の iTXt / tEXt / zTXt（`XML:com.adobe.xmp`、非圧縮・zlib 圧縮）、JPEG の標準 APP1 XMP。Extended XMP・16 MiB 超は警告してスキップ（壊れた圧縮テキスト XMP も警告スキップ）。BMP / GIF からは取得しない。 |
| `jpeg_transcode` | `auto` | JPEG 入力時の扱い。`auto`: JPEG なら可逆トランスコード（ただし `keep_exif`・`keep_icc`・`keep_xmp` がすべて true のときのみ。false のフラグがある場合や失敗時は WIC 画素エンコードへフォールバック）。`on`: 可逆トランスコードを必須とし、失敗時やメタデータ除去フラグがある場合はエラー。`off`: 常に WIC でデコードして画素としてエンコード。 |
| `outdir` | （空） | 出力先フォルダ。空 = 入力と同じフォルダ。環境変数（`%USERPROFILE%` など）展開可。相対パスは exe のフォルダ基準。存在しないフォルダは自動作成。 |
| `suffix` | `_jxl` | 出力名に付ける接尾辞。PhotoLab の中間ファイル接尾辞（`temp_suffixes`）は常に除去してから付与。空にすると `元名.jxl`。パス区切り（`\` `/`）やファイル名に使えない文字（`: * ? " < > |`）は指定不可（ini では警告して無視、CLI ではエラー）。 |
| `temp_suffixes` | `_DxO, _openWith` | PhotoLab の中間ファイルと判定する接尾辞（カンマ・セミコロン・空白区切り、大文字小文字区別なし、長いものから照合）。ここに書いた一覧が既定値を置き換える。例: `temp_suffixes=_DxO, _openWith, _NewSuffix`。 |
| `overwrite` | `true` | 既存の出力ファイルを上書きする。`false` なら `-1`, `-2` … と連番を付ける（競合時は置換せずリトライ）。`true` でも既存ファイルが別プロセスに開かれている・読み取り専用等で置き換えできない場合は、短いリトライ後に `-1`, `-2` … の別名で保存して `note:` を出す（既存ファイルは変更しない）。同じ実行内の別入力や生成済み出力とは衝突させず、常に別名へ退避する。 |
| `delete_temp` | `true` | `temp_suffixes` に一致する中間ファイルを正常エンコード後に削除する。 |
| `log` | `true` | `%LOCALAPPDATA%\pljxl\pljxl.log` に追記（2MB を超えたら `.old` にローテーション）。 |
| `gui_errors` | `true` | コンソールなしで起動されたとき、エラーをメッセージボックスで表示する。 |
| `progress` | `true` | 進捗表示を有効にする。コンソールあり（ターミナル実行）の場合は 2 つ以上の入力で 1 行の進捗バー（例: `[##########----------]  50% ( 5/10)`）を表示（リダイレクト時は非表示）。コンソールがなく、標準出力・標準エラーがパイプやファイルへリダイレクトされていない場合（PhotoLab 起動時など）のみ、小さな最前面の進捗ウィンドウを表示し、1 ファイルでもアニメーションする不定形バーを出す（全ファイル完了で自動的に閉じる）。`--quiet` で無効。ログファイルには書かない。CLI の `--no-progress` でも無効にできる。 |
| `jobs` | `0` | 同時に処理する入力ファイル数。`0` は自動（既定。論理 CPU 数を使用し上限 4）、`1` は逐次実行、2 以上は明示指定。`threads=0` のとき、`jobs` が 2 以上なら画像内ワーカー数を `最大1（論理 CPU 数 ÷ jobs）` に分割する。`threads` を明示した場合はその値を 1 ファイルあたりに使う。CLI の `--jobs N` で上書きできる。 |

### 優先順位のまとめ

- ini: `lossless=true` → `quality` → `distance` の順で優先。
- CLI: `-q` / `-d` / `--lossless` は最後に指定したものが有効（ini の設定を上書き）。
- `quality=100` と `distance=0` は内部的に lossless として扱われます。

## おすすめ設定の目安

- **汎用（既定）**: `distance=1.0`, `effort=5`, `lossy_bits=8`（視覚的にロスレス、写真向け。Windows 11 のフォトでも正しく表示される）
- **10/12/16bit の非可逆 JXL を libjxl 系ビューアで見たい**: `lossy_bits=10` / `12` / `16`（16bit 入力のみ。Windows 11 のフォトでは正しく表示されない）
- **完全可逆で保存したい**: `lossless=true`（16bit 入力の階調をそのまま保持、ICC もバイト単位で保持。ファイルサイズは大きい。16bit 出力のため Windows 11 のフォトでは正しく表示されず、Firefox など libjxl 系ビューアで閲覧する）
- **サイズを抑えたい**: `distance=2.0`〜`3.0`（用途に応じて）
- **高画質・大きめ**: `distance=0.5`〜`0.8` または `quality=95`
- **さらに時間をかけて高画質を狙いたい**: `effort=7`〜`9`（時間とファイルサイズが増える傾向がある。同じサイズ帯で画質を上げたい場合は `distance` を下げる方が効率的）
- **速く処理したい / CPU を制限したい**: `effort=4`〜`5`、`threads=1`〜`4`
- **JPEG の再圧縮を避けたい**: `jpeg_transcode=auto`（既定）のまま JPEG を渡す

## 圧縮サイズの目安

合成テスト画像（1800×1200、sRGB、ICC 588 バイト、EXIF・XMP 付き）で計測した参考値です。実際の写真では内容により大きく異なります。

| 条件 | サイズ |
|---|---:|
| 入力 16bit TIFF（無圧縮） | 12.36 MB |
| `pljxl` 既定（`distance=1.0`, `effort=5`, lossy） | 約 130 KB |
| `distance=0.5` | 約 354 KB |
| `distance=3.0` | 約 21 KB |
| `--lossless`（16bit modular） | 約 3.03 MB |
| `--lossless -p`（progressive modular） | 約 9.26 MB |
| 入力 JPEG（787 KB）→ JPEG 可逆トランスコード | 約 538 KB |

※ 上記は滑らかな合成画像の値であり、実際の写真では lossy の圧縮率はこれより低くなります。JPEG 可逆トランスコードは元の JPEG に対する比率の目安としてください。

## 制限事項・補足

- 保持するメタデータは **ICC プロファイル・EXIF・XMP** です。IPTC は検出時に `note:` を出してスキップします（JPEG 可逆トランスコード時は libjxl が保持するものを除く）。JUMBF / JPEG コメント / PNG テキストチャンクはコピーしません。
- XMP の取得は、TIFF はタグ 700（WIC で取れなければクラシック TIFF の IFD0 を直接解析）、PNG は iTXt / tEXt / zTXt の `XML:com.adobe.xmp`（非圧縮・zlib 圧縮）、JPEG は標準 APP1 XMP のみです。壊れた PNG の圧縮テキスト（iTXt / zTXt）や JPEG の Extended XMP は警告を出してスキップします。BMP / GIF 入力には EXIF / XMP はありません（ICC は WIC が返す場合のみ保持）。
- 色変換は行いません。出力の色は PhotoLab のエクスポート設定（埋め込まれる ICC）に依存します。
  - ロスレス（modular）: ICC をバイト単位で保持します。
  - 損失あり（VarDCT/XYB）: libjxl の仕様により、色プロファイルは内部表現で保持され、デコーダが返す ICC プロファイルは元のバイト列と同一にはなりません（色空間の意味は保持されます）。
- グレースケール画像には GRAY 用 ICC プロファイルのみ埋め込めます。RGB 用 ICC が付いたグレー画像は ICC をスキップし、グレーの sRGB としてエンコードします（libjxl の制約）。
- 損失ありモードでは XYB 色空間でエンコードされます（`uses_original_profile=false`）。そのため、JXL デコーダが返す ICC は sRGB または色情報から再構成したプロファイルになります。
- **8bit 超 JXL と Windows 11 のフォト／エクスプローラ**: Microsoft の JPEG XL Image Extension（WIC コーデック、1.2.73.0 で確認）は 10/12/16bit の SDR JXL をすべて half float にデコードします。フォトはこれを誤って描画し、読み込み完了後に色が淡くなる・暗くなるなどの症状が出ます（Firefox など libjxl 系ビューアでは正常）。pljxl は非可逆出力を既定で 8bit にすることでフォトでの表示に対応しています。`lossy_bits=10`/`12`/`16`（16bit 入力）と `lossless=true`（16bit 入力）の 8bit 超出力では `note:` を表示します。この場合フォトでは正しく表示できないので、libjxl 系ビューアを使用してください。
- 出力コンテナ: EXIF または XMP を埋め込む場合はコンテナ形式（メタデータボックス付き）、どちらも無い場合（`--no-exif` と `--no-xmp`、または元画像に両方無い場合）は raw codestream です。
- EXIF ボックスは libjxl 公式エンコーダと同じ形式（先頭に 4 バイトの TIFF ヘッダオフセット、続いて `Exif\0\0` を除いた TIFF 構造）で、非圧縮（`brob` 圧縮なし）で格納します。
- XMP は `xml ` ボックスに XMP パケットをそのまま格納します（非圧縮、16 MiB まで）。XMP のみの画像でもコンテナ形式になります。
- EXIF のサイズ上限は実質的にメモリと EXIF 読み込み上限（JPEG/PNG はファイル先頭 64 MiB、TIFF は WIC メタデータ再構築で 65 KB 目安）によります。
- JPEG 可逆トランスコードは `JxlEncoderAddJPEGFrame` を使用します。CMYK JPEG や一部の特殊な JPEG はトランスコードできないことがあります。トランスコード時は EXIF・XMP・ICC を保持する必要があるため、`--no-exif` / `--no-icc` / `--no-xmp` のいずれかがあると `auto` は画素エンコードへフォールバックし、`on` はエラーになります。
- JPEG 可逆トランスコード時は、`distance` / `quality` / `lossless` / `progressive` は画素データに影響しません（`effort` はトランスコードの圧縮努力に影響します）。
- メタデータの警告（`note:`）はコンソールと `%LOCALAPPDATA%\pljxl\pljxl.log` に記録されます。
- PNG の圧縮テキスト XMP（iTXt / zTXt）は zlib で展開して保持します。展開結果が 16 MiB を超える場合や壊れている場合は警告してスキップします。
- アルファチャンネル付きの PNG/TIFF は、アルファを合成せずに破棄して RGB としてエンコードします（alpha は extra channel として保持しません）。
- 動画・アニメーション・複数フレームには対応しません（先頭フレームのみ）。
- 260 文字を超える長いパスは未対応です（Windows の `longPathAware` 未対応）。
- libjxl はソース無改造です。必要なサブモジュールは `highway` / `brotli` / `skcms` のみで、`lcms` / `sjpeg` / `libpng` / `zlib` / `libjpeg-turbo` は使いません。
- Windows x64 のみ対応です（ARM64 は未対応）。
- ログには処理したファイルのフルパスが記録されます（`%LOCALAPPDATA%\pljxl\pljxl.log`、ローカル専用）。
