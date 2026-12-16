# タスクリスト

> **2026-12-16 の注記(棚卸し)**: 計画の `logic/tracker.py`・`logic/adapter.py`・`vision/recognizer.py`・`vision/describe.py` は作られていない。実際は、作業用の実行ループ `plugins/monopoly/runtime.py` と、`logic/state_update.py`・`snapshot.py`・`ledger.py`・`trade_advisor.py`・`vision/*_reader.py` で進めた(`test_trade_policy.py` は実在)。**`MonopolyPlugin` は骨組みのまま**で、`recognizer`・`rules`・`strategy`・`executor` は `NotImplementedError` を返すため、`bglm run --game monopoly` はまだ使えない。プラグイン化は `.steering/20261104-monopoly-autoplay-handoff` の 11 番に集約する。このファイルの未チェックは、実機での座標確認を除き、そちらで管理する。

<!-- 以下「タスク完了の原則」「タスクをスキップ・変更してよい唯一のケース」は
     正本 `~/.claude/skills/steering/SKILL.md`(モード2)からの**意図的な転記**である。
     このタスクリスト単体でもルールが機能するようにするため。
     変更時は必ず正本(SKILL.md)を先に更新し、その後ここへ反映する。 -->


## タスク完了の原則

このファイルは作業の正式な進捗記録である。全タスクが `[x]` になるまで作業を続ける。

### 進捗記録の規則
- タスクは完了した直後に、1件ずつ `[x]` にする(まとめて更新すると、中断時に未実装のタスクが完了扱いで残るため)
- タスクを残してよいのは、下記「タスクスキップが許可される唯一のケース」に該当する場合だけ。「時間の都合」「複雑すぎる」「後回し」はスキップの理由にならない
- 未完了タスク(`[ ]`)が残っている状態で、作業を終了しない

### 実装可能なタスクのみを計画
- 計画段階で「実装可能なタスク」のみをリストアップ
- 「将来やるかもしれないタスク」は含めない
- 「検討中のタスク」は含めない

### タスクスキップが許可される唯一のケース
以下の技術的理由に該当する場合のみスキップ可能:
- 実装方針の変更により、機能自体が不要になった
- アーキテクチャ変更により、別の実装方法に置き換わった
- 依存関係の変更により、タスクが実行不可能になった

スキップ時は必ず理由を明記:
```markdown
- [x] ~~タスク名~~(実装方針変更により不要: 具体的な技術的理由)
```

### タスクが大きすぎる場合
- タスクを小さなサブタスクに分割
- 分割したサブタスクをこのファイルに追加
- サブタスクを1つずつ完了させる

---

## 着手の条件

- フェーズ1〜3(入力、骨組み、操作の座標確認、executor)は、計画 1・2 の完了を待たずに進められる
- フェーズ4以降(状態の追跡の実機接続、段階 A〜C)は、計画 1(`20261102-monopoly-cash-reader`)と計画 2(`20261102-monopoly-log-reader`)の完了が前提

## フェーズ3の実績メモ(2026-11-02、ユーザー指示「作業には影響しない」のもとで実施)
- 確定の操作は押していない。取り消せる操作だけ実機で確認: Log の開閉、Manage → 拡大盤 → Return、Trade → Cancel → 確認の Yes(取引は成立していない)
- executor の Roll と End Turn を、実機で 1 回ずつ通した。Roll は成功(結果のカード表示が割り込んだ。閉じると盤に戻る)
- 座標の一覧: `COORDINATES.md`。参照画像からの座標(Buy Yes、Make Changes、Accept Trade など)は、実機での確認が未了
- 未了: 前面のアプリの確認(入力の前に dumpsys で確かめる)、Buy/Pass/Bid/建設/取引の受け答えの executor、強制終了からの復帰(フェーズ7)

## フェーズ4の途中記録(2026-11-02、画面に依らない部分)
- `logic/tracker.py` を作った。出来事(Rolled、Landed、Bought、ObservedCash)を 1 つずつ適用する。位置、所持金は `rules.py` の計算を使う
- 所有は、観測した購入の出来事からだけ更新する。カードのマスは、内容が分からないため未確定にする
- 所持金が読み取りと違えば未確定にする。一致すれば解消する(再読み取りで確かめる)
- テスト 6 件。期待値は実機の記録(オレンジ 28 の 2 倍賃料など)から手で書いた
- 未了: 出来事の読み取り(計画 2 の出目が読めないため、Rolled は入力できていない)、実機の対局での照合

## フェーズ1・2の実績メモ(2026-11-02)
- `HoldDrag` を追加(`hold_drag_script` で shell 1 回にまとめる)。ユニットテスト 5 件追加。`tests/common` 全件と mypy・ruff・lint-imports は通過
- 実機での `HoldDrag` の確認(2026-11-02、Roll 待ちの状態で実施):
  - 試験 1(待ち時間なし): 1 回目は反映。2 回目は、ロールの結果の後にカード(コミュニティ・チェスト)が出た(反映は済み)。試験 2: 6 回成功、7 回目は反映されず(Roll 表示のまま)
  - 試験 3(失敗時に 1 回だけ振り直す): 3 回目で、2 回試しても反映されず
  - 試験 4(ロール表示の直後に 3 秒待ってから押す): 12 回中 12 回成功。うち 10 回は 1 回目で成功、2 回は振り直しで成功
  - 結論: 押す前に盤が落ち着くまで待つ必要がある。受け入れ条件(10 回連続)は、振り直しを 1 回まで認めれば満たす。振り直しを認めない場合は、待ち時間を含めて満たしていない(1 回目だけで 10 回連続は未達)
  - 実機の操作は、ユーザーが対局の盤面を手で変えたため、この後は止めた
- 待ち時間の決まり: ロール表示が出てから押すまで 3 秒以上(フェーズ 3 の executor の前提に入れる)
- 設定 `config/monopoly.toml` は `load_game_config` で読めることを確認。プラグインは `PluginRegistry().load("monopoly")` で登録される。未実装の部品は NotImplementedError で止まる(テスト 7 件)

## フェーズ1: 入力の拡張(共通基盤)

- [x] `core/models.py` に `HoldDrag` を追加し、`InputAction` と `action_to_dict` に反映する
- [x] `infrastructure/adb_device.py` に `HoldDrag` の実行を追加する(`input motionevent DOWN → 保持 → MOVE × N → UP` を 1 回の `adb shell` にまとめる。`-s` つき)
- [x] ユニットテスト: 生成される adb コマンドの内容、座標の検査(負の値は拒否)、`HoldDrag` の引数の検査
- [ ] `docs/04_REPOSITORY-STRUCTURE.md` / `docs/02_FUNCTIONAL-DESIGN.md` に、共通基盤の変更(インターフェースの不足として記録)を追記する
- [ ] 実機(`-m device`)で、Roll ボタンの位置から `HoldDrag` を実行し、Roll が反映されることを確認する(10 回連続。ユーザーが対局中であることを事前に確認する)
- [ ] 保持時間の下限を、実機で確かめて記録する(`RESULT.md` の「未確認: 保持時間の下限」を更新)

## フェーズ2: プラグインの骨組みと設定

- [x] `config/monopoly.toml` を作る(端末 SHG11 のシリアル、`input_space`、`confidence_threshold`、再試行回数、画面変化の待ち時間)。値の根拠をコメントに書く
- [x] `logic/moves.py` に手の型を定義する(Roll、EndTurn、Buy、Pass、Bid、Forfeit、Build、Sell、Mortgage、Unmortgage、AcceptTrade、DeclineTrade、PostBail、UseCard)
- [x] `plugins/monopoly/__init__.py` に `MonopolyPlugin` と `create_plugin()` を作る(未実装の部品は、呼ばれたら明示的に失敗する形にしない: 骨組みの時点では recognizer/executor を後のフェーズで差し込む)
- [x] `PluginRegistry.load("monopoly")` が通るテストを書く(`GamePlugin` の形、`name` の一致)
- [ ] `docs/04_REPOSITORY-STRUCTURE.md` のゲーム追加の手順(`config/<game>.toml`、`assets/`、`tests/`)に沿って、不足のディレクトリを作る

## フェーズ3: 操作の座標確認と executor

- [ ] 手ごとの座標を、実機で操作して確かめる(1 手ずつ、画面で結果を見る。戦績に関わる Buy の確定などは、ユーザーに対局中であることを確認してから)
  - [ ] Roll(フェーズ 1)、End Turn
  - [ ] Buy → Yes、Pass → Yes(FOR SALE 表示の Buy / Pass を含む)
  - [ ] オークション: Bid → キーパッドの数字 → ACCEPT、Forfeit
  - [ ] 刑務所のダイアログ: Yes / No、収監中の Roll 表示での PostBail / UseCard
  - [ ] Manage → IMPROVEMENTS → + / - → Make Changes → Yes。Manage が拡大盤を開く場合と、Return の効き方
  - [ ] 取引の受け答え: Accept Trade / Decline Trade
- [x] 確かめた座標と手順を `COORDINATES.md` に書く(画面名、座標、確認した日、画面の変化)。確定の操作は押さず、参照画像からの座標は「参照」と明記
- [x] `vision/executor.py` を作る(手ごとの前提画面の確認、タップ列、画面変化の確認、再試行の上限)。作ったのは Roll、End Turn、取引のキャンセル、収監の保釈。Buy・Bid・建設・取引の受け答えは未実装(確定の操作を含むため、座標の確認後に追加)
- [x] 前面のアプリが Monopoly であることの確認を、入力の前に行う(`adb shell dumpsys window` の focus)。違えば入力を送らない。`AdbDevice.focused_package()`(テスト 3 件)。実機で `com.eamobile.monopoly_na_wf` を確認
- [x] executor のユニットテスト: 偽の `GameIo`(画面を差し替える)で、想定の画面なら成功、想定外の画面なら入力を送らずに失敗、画面が変わらなければ再試行して上限で停止(`test_executor.py` 7 件)

## フェーズ4: 状態の追跡

- [ ] `logic/tracker.py` を作る
  - [ ] 状態の型(位置、所持金、所有、家、抵当、刑務所、未確定の理由)
  - [ ] 出来事による更新(出目 → 位置、購入・落札・取引 → 所有、カード、刑務所)
  - [ ] 賃料の予測(`rules` の計算を使う)と、所持金の整合検査。GO 通過の +200 を含める
  - [ ] ずれたときの再読み取りの要求と、`Unresolved` への遷移・解消
  - [ ] 所有は、観測した出来事からだけ更新する(画面の見た目では上書きしない)
- [ ] ユニットテスト(期待値は実機の記録から手で書く)
  - [ ] 2 倍の賃料: オレンジ(28 / 28 / 32)、Mediterranean 4、Ventnor 44(RULES.md の 2026-11-02 の記載)
  - [ ] GO 通過の +200 が Log に出なくても整合すること
  - [ ] 所持金が予測と違うとき、`Unresolved` になり、判断が止まること
  - [ ] 手動対局の第 99 手番(Community Chest 2 へ進み GO を通過、+200 と +100 で 462)の再現
- [ ] 手動対局の記録(journal)の出来事の列を入力にして、所持金の予測が記録と合うことを確かめる(合わない箇所は、記録の誤りか実装の誤りかを分類して `OBSERVATIONS.md` に書く)

## フェーズ5: 方針と手の対応、認識(計画 1・2 の完了後)

- [ ] `logic/adapter.py` を作る
  - [ ] 画面と状態から合法な手を決める `MonopolyRules.legal_moves`
  - [ ] `MonopolyStrategy.choose`: `ExpectedValuePolicy` の判断(購入、入札の上限、建設、取引の受け答え)を手に変える
  - [ ] `apply` / `diff`: 手の後の予測と、実際の状態の差
- [ ] adapter のユニットテスト: 画面ごとに合法手が正しいこと、既存の方針のテスト(`test_trade_policy.py`)が通ること
- [ ] `vision/recognizer.py` を作る(画面の判別 → `UiKind` への対応 → 所持金・出目・Log の読み取り → `tracker` の更新 → `Recognition`)
- [ ] `vision/describe.py` を作る(評価用の分解)
- [ ] recognizer の統合テスト: 録画画像の列と偽の `GameIo` で、正常な手番と、想定外の画面での停止
- [ ] `MonopolyPlugin` に recognizer / rules / strategy / executor を差し込む
- [ ] `bglm run --game monopoly` が起動して、画面を取得し、認識の結果をログに出すこと(入力は送らない設定)を確認する

## フェーズ6: 実機での検証

- [ ] 段階 A(読み取りのみ): ユーザーが進めている対局を、入力なしで 20 手番観察する。tracker の状態を、画面の所持金・位置・所有と照合する。ずれた箇所を分類して直す
- [ ] 段階 B(基本の手): step モードで、Roll → 購入または見送り → End Turn を 10 手番、停止なく進める。誤入力が 0 回であることを確認する
- [ ] 段階 C(全部の手): オークション、刑務所、建設、取引の受け答えを含めて、auto モードで 1 局を最後まで進める
  - [ ] 停止した場合は、停止の理由と画像を確認し、設計の想定内か想定外かを分類する。想定外は直して、再実行する
- [ ] 実機で未確認のルールを、停止の記録から確認する(会社の支払い、家の個数の上限、抵当解除の利息など)。確認できたものを RULES.md に追記する

## フェーズ7: 強制終了からの復帰

- [ ] アプリの強制終了を検知する(`pidof`、画面が main_menu / ホームに変わったこと)
- [ ] メインメニューの PLAY NOW → Resume の操作の座標を実機で確かめ、executor に入れる(新しい対局は始めない。Resume が出なければ停止)
- [ ] 復帰後の tracker の巻き戻しを作る(保存時点の記録まで。巻き戻せなければ未確定にして停止)
- [ ] ユニットテスト: 強制終了の検知、Resume の分岐、巻き戻し
- [ ] 実機で、強制終了(`adb shell am crash` ではなく、ユーザーが再現した場合、または記録された事例の再生)からの復帰を確認する。意図的にアプリを壊す操作は、ユーザーに確認してから行う

## フェーズ8: 品質チェックと修正

- [ ] すべてのテストが通ることを確認(`uv run pytest`)
- [ ] リントエラーがないことを確認(`uv run ruff check src tests`、`uv run ruff format --check .`)
- [ ] 型エラーがないことを確認(`uv run mypy`)
- [ ] import 規則を確認(`uv run lint-imports`)
- [ ] 実機テスト(`uv run pytest -m device`)を実行して結果を記録する
- [ ] `.\scripts\check.ps1` を実行して通ることを確認

## フェーズ9: ドキュメント更新

- [ ] `docs/04_REPOSITORY-STRUCTURE.md` の実装ファイル一覧に、monopoly の追加分を追記する
- [ ] `docs/02_FUNCTIONAL-DESIGN.md` に、`HoldDrag` と Monopoly の状態追跡の要点を追記する(責務の重複を避け、正本を参照する)
- [ ] `.steering/20261101-phase-monopoly/RESULT.md` に、実機の操作(座標、`HoldDrag`)と、段階 A〜C の結果を追記する
- [ ] `CLAUDE.md` の「実機の操作」に、Monopoly の操作の要点を足す(100 行以内を守る。重複は統合する)
- [ ] memory の `monopoly-device-session-2026-11-01` を、現状に合わせて更新または削除する
- [ ] 実装後の振り返り(このファイルの下部に記録)

---

## 実装後の振り返り

### 実装完了日
(未完了)

### 計画と実績の差分

**計画と異なった点**:
- (未記入)

**新たに必要になったタスク**:
- (未記入)

**技術的理由でスキップしたタスク**(該当する場合のみ):
- (未記入)

**注**: ここに記載するのは技術的理由によるスキップだけである。「時間の都合」「難しい」は該当しないため、そうしたタスクはスキップせずに完了させる。

### 学んだこと

**技術的な学び**:
- (未記入)

**プロセス上の改善点**:
- (未記入)

### 次回への改善提案
- (未記入)
