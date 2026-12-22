#!/usr/bin/env bash
# 供工作流 `source` 的共享脚本，别在各个 .github/workflows/*.yml 里各写一份。
#
# 来路（2026-08-26 盘点无人值守链）：push 重试这件事当时在八个工作流里有
# 四种写法，三种是坏的，而且坏法各不相同：
#   - `git pull --rebase` 裸调、没有 `|| abort`（interview-auto-render、
#     oncourt-interviews 采集步）：`bash -e` 下 rebase 一失败整步立刻死，
#     重试循环一次都轮不到；就算不带 -e，rebase 停在半路，后面每次重试
#     都报 "rebase in progress"，循环被毒死
#   - 干脆没有重试（auto-push-explainer 的预占/记账、auto-push-reel 的
#     复制页/记账）：main 现在每小时被自动任务提交好几次，裸 push 撞车
#     的概率早就不是当年的量级；发布链在这儿红一次，那条片子就静默不发了
#     （auto-push-* 由 push 事件触发，失败没有任何东西会重触发）
#   - `pull --rebase || abort` 再重试（orchestrate 的 state 步）：对**同一个
#     文件的内容冲突**无解——abort 之后什么都没变，重试只会撞同一个冲突。
#     那一处不该用这份脚本，见 tools/merge_orchestration_state.py
#
# 这份脚本管的是前两类：**各写各的文件、冲突本来就极少**的提交（per-slug
# 的账本、复制页、spec 草稿、采集数据）。对它们，push 被拒几乎总是「别的
# run 刚推过 main」的时序撞车，rebase 一次就过，重试就是全部所需。
# 真正会内容冲突的共享 JSON（orchestration_state）走三方合并那条路。

# push_with_rebase_retry <ref> [attempts]
#   把已经 commit 好的 HEAD 推到 origin/<ref>；被拒就 rebase 到最新再试。
#   rebase 失败（冲突/锁）时 abort 干净再进下一轮——别把半截 rebase 留给
#   下一次重试。全部失败返回 1，让调用方自己决定这算不算整步失败。
#
#   ⚠️ **退避睡在 rebase 之前，rebase 完立刻推**（2026-09-28）。原来是
#   「push 被拒 → rebase → 睡 3~19 秒 → push」：睡在拿到远端和推之间，main 在
#   那几秒里又被别的 run 推过，下一次 push 照样被拒。frame-grab 手搓的同形循环
#   （睡 5~35 秒）在 run 36317540680 五次全红，每一轮远端都往前走了一格——main
#   忙的时候十几秒一个提交。先睡、再 rebase、再立刻推，撞车窗口只剩 rebase 那一两秒。
#   最后一轮被拒就不再白拉一趟。判据 test_共享的push重试脚本形状要对。
push_with_rebase_retry() {
  local ref="$1"
  local attempts="${2:-5}"
  local attempt
  for attempt in $(seq 1 "$attempts"); do
    if git push origin "HEAD:${ref}"; then
      return 0
    fi
    [ "$attempt" -lt "$attempts" ] || break
    echo "push 被拒（第 ${attempt}/${attempts} 次），退避一会儿再 rebase 到最新、立刻重推"
    sleep $((attempt * 2 + RANDOM % 4))
    # --autostash：工作树常有未跟踪/未暂存的产物（临时文件、别的步骤的
    # 中间物），没有它 rebase 会报 unstaged changes 直接失败（真踩过）。
    git pull --rebase --autostash origin "$ref" \
      || { git rebase --abort 2>/dev/null || true; }
  done
  echo "::error::连续 ${attempts} 次都没能推上 origin/${ref}"
  return 1
}

# 仅用于已提交的采访共享账本；base/ours 必须在 commit 前快照。
# 每次在远端最新树上重放本次记录，不用文本 rebase 反复撞同一 JSON 冲突。
push_interview_dispatch_retry() {
  local ref="$1" base="$2" ours="$3" attempts="${4:-5}"
  local attempt theirs state="data/interview_render_dispatched.json"
  theirs=$(mktemp) || return 1
  for attempt in $(seq 1 "$attempts"); do
    if git push origin "HEAD:${ref}"; then
      rm -f "$theirs"
      return 0
    fi
    if [ "$attempt" -eq "$attempts" ]; then break; fi
    sleep "${GIT_PUSH_RETRY_SLEEP:-2}"
    git fetch origin "$ref" || { rm -f "$theirs"; return 1; }
    git show "FETCH_HEAD:$state" > "$theirs" \
      || { rm -f "$theirs"; return 1; }
    python3 tools/merge_orchestration_state.py --kind interview \
      --base "$base" --ours "$ours" --theirs "$theirs" --out "$state" \
      || { rm -f "$theirs"; return 1; }
    git reset --mixed FETCH_HEAD || { rm -f "$theirs"; return 1; }
    git add "$state" || { rm -f "$theirs"; return 1; }
    if git diff --cached --quiet; then
      rm -f "$theirs"
      return 0
    fi
    git commit -m "data: interview render dispatch 记录" \
      || { rm -f "$theirs"; return 1; }
  done
  rm -f "$theirs"
  echo "::error::采访 dispatch 账本连续 ${attempts} 次推送失败"
  return 1
}
