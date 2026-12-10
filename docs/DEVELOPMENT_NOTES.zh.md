# 同频 Campus 开发笔记（历史记录）

当前学生端使用 React、TypeScript 与 Next.js，沿用原校园产品的配色、侧栏和资料卡设计。Django 同源提供首页和 /api/v1 接口；注册登录、资料、照片、核验、拉黑、举报、暂停及注销复用已有 P0 业务服务。PRODUCT.md 1.6 为当前范围依据。

这是本机开发版，尚未部署线上后端。旧 JavaScript 原型（dist）和旧 P0 页面（account）保留供回滚，旧学生库保留，已只读导入同库兼容表。AI、兴趣匹配和活动报名仍在筹备。后续手机 App 或桌面软件的界面可能需要适配或重写。

## 启动新版 React + Django

项目 .venv 中使用 Python 3.12、Django 5.2 LTS；frontend 使用 Node.js 20.9+、pnpm 11、Next.js 16、React 19 和 TypeScript。首次安装前端依赖：

```sh
cd frontend
pnpm install --frozen-lockfile
cd ..
```

双击 start-django.command 会检查环境、构建前端、应用 Django 迁移并启动服务。也可手动运行：

```sh
source .venv/bin/activate
python scripts/build_frontend.py
python django_project/manage.py migrate
python django_project/manage.py runserver 127.0.0.1:8000
```

- 学生端：http://127.0.0.1:8000/
- SimpleUI 管理后台：http://127.0.0.1:8000/admin/
- 后端集成说明：http://127.0.0.1:8000/backend/
- 健康检查：/api/v1/health/（只代表进程存活）

管理后台使用 SimpleUI（django-simpleui 2026.1.13），默认简体中文（zh-hans），标题为“同频 Campus 管理后台”。静态资源从本机加载，关闭使用统计和服务器信息模块。保留 Django 登录、权限及 CSRF；只允许管理路由同源嵌入（SAMEORIGIN），其他页面保持 DENY。正式部署还需 collectstatic 并配置静态文件服务。

学生账号使用邮箱验证码，与 Django 管理员账号独立。不能用管理员用户名和密码直接登录学生端。开发默认使用本机测试收件箱，不发送真实邮件，请使用虚构 example.test 邮箱。验证码仅能在本机读取，不能从网页 API 读取：

```sh
python django_project/manage.py campus_operator mailbox
python django_project/manage.py campus_operator queue --reviewer operator-name
python django_project/manage.py campus_operator approve-user USER_ID --reviewer operator-name
python django_project/manage.py campus_operator approve-photo MEDIA_ID --reviewer operator-name
python django_project/manage.py campus_operator cleanup
```

核验与媒体审批沿用运维命令，不在 SimpleUI 自动暴露学生私密资料。未配置 MINIMUM_AGE 和 VERIFICATION_POLICY 时保持发布限制。开发邮件模式不验证邮箱归属，真实 SMTP 投递需单独验收。

## 数据与接口边界

用户信息资料由 Django ORM 写入，账号会话等其余学生数据尚未迁入 Django ORM，继续复用 server/core.py 服务层。当前管理员与学生业务使用 .runtime/django.sqlite3 中不同的账号体系和数据表；相关写入在同一 Django 事务提交。私密照片、加密密钥和测试收件箱仍位于 .runtime/django-campus。旧学生库只读导入后保留，不覆盖旧数据，运行时资料均不提交 Git。

浏览器只访问同源 /api/v1；写入同时携带 Django 的 X-CSRFToken 和学生会话的 X-Campus-CSRF。学生会话使用 HttpOnly、SameSite=Strict Cookie，生产增加 Secure；私密字段不会进入公开资料响应。前端不在 localStorage 保存凭证或资料。API 字段与旧 P0 契约一致，Django /config 额外返回 django_csrf、backend 和 frontend。

生产需要 DJANGO_ENV=production、DJANGO_SECRET_KEY、DJANGO_ALLOWED_HOSTS 和 PostgreSQL DJANGO_DATABASE_URL；学生服务沿用同一 DJANGO_DATABASE_URL，并要求 PROFILE_ENCRYPTION_KEY 与 STUDENT_HASH_KEY，以及真实邮件配置；切换后不再设置 CAMPUS_DATABASE_URL。应用不自动读取 .env。真实 PostgreSQL、容量、域名、区域、私有存储和生产部署仍待验收；Sites 静态托管不能运行本机 Python 后端，线上原型尚未替换。

## 完整验证

```sh
python scripts/verify.py
python scripts/check_environment.py
python -m pip check
```

检查包含旧 P0 业务/HTTP、React 交互及 API 客户端、TypeScript、Next.js 生产构建、Django 系统和迁移、学生 API 与权限、静态资源、运行时资料排除。每次改动全部通过后创建 Git commit。测试使用临时数据库与虚构资料；本机通过不代替生产验收。

## 回滚

旧入口仍可通过 start-dev.command 运行，原型页面为 /demo/。回滚源码前先停止开发服务器并检查数据库兼容性；新版没有修改旧库。新学生数据与管理员账号不随 Git 回滚，请保留数据库、私密运行时目录和对应密钥。切换前旧学生库已作为只读源导入，不可再次用旧文件覆盖新增记录；完整 ORM 迁移仍须独立验收。

## 启动本机开发版

本机已于 2026 年 11 月 6 日创建项目独立 Python 3.12 虚拟环境 `.venv`，不继承系统或 Codex 共享环境的 site-packages。进入本目录后，在当前终端激活并检查：

```sh
source .venv/bin/activate
python scripts/check_environment.py
python -m pip check
```

激活只影响当前终端，不会自动改变其他已打开的终端。也可以直接使用 `.venv/bin/python`，效果相同。退出激活使用 `deactivate`。`.venv` 已被 Git 忽略，不随代码提交。

重建时使用 Python 3.12 创建 `.venv`，再安装本次记录的确切版本；`server/requirements.txt` 保留允许的版本范围，`server/requirements.lock` 记录本机已验证的依赖快照：

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r server/requirements.lock
python -m pip install -r server/requirements-dev.txt  # shellcheck for the deploy-script test; local only
python scripts/check_environment.py
python scripts/verify.py
```

此环境同时服务于旧 Python P0 后端和新 Django 项目，不代表 P0 业务迁移已完成。

此电脑可以双击 `start-dev.command`，或在安装 `server/requirements.txt` 的 Python 3.12 环境中运行：

```sh
MAIL_MODE=development python3 server/serve.py
```

打开 http://127.0.0.1:5173 。请只用 `example.test` 邮箱及虚构资料。页面获取验证码后，在另一个终端查看本机测试收件箱：

```sh
MAIL_MODE=development python3 server/manage.py mailbox
```

测试模式不会发送邮件或核实邮箱归属。默认不配置年龄准入及学校核验规则，资料可以保存但不能发布。正式配置见 `.env.example`，值需导入进程环境；应用不自动读取 `.env`。

## 验证与提交

每次改动必须编写或更新相关测试，交付前全部测试和验证通过，然后创建对应 Git commit。完整约定保存在 AGENTS.md。

```sh
python3 scripts/verify.py
git diff --check
git add <本次相关文件>
git commit -m "描述本次实际改动"
```

检查覆盖业务、数据库事务、并发、HTTP 会话和来源保护、JavaScript 语法、接口契约及运行时文件排除。正式上线的独立验收门槛见 `docs/IMPLEMENTATION.md`；本机检查通过不代表 PostgreSQL、真实邮件、容量或生产部署已通过。

## 管理与清理

管理工具仅供获授权的本机运维使用，依赖操作系统权限。没有公开管理接口，`--reviewer` 仅记录实际操作者，不能替代身份认证。

```sh
python3 server/manage.py queue --reviewer operator-name
python3 server/manage.py review-user USER_ID --reviewer operator-name
python3 server/manage.py approve-user USER_ID --reviewer operator-name
python3 server/manage.py approve-photo MEDIA_ID --reviewer operator-name
python3 server/manage.py review-report REPORT_ID --reviewer operator-name
python3 server/manage.py resolve-report REPORT_ID --reviewer operator-name
python3 server/manage.py cleanup
```

资格批准要求先配置核验政策。图片在本机私有目录 `.runtime/media`，人工查看后才能批准。还支持 reject-user、reject-photo、ban-user。清理可重试；正式运行需配置外部调度和告警。密钥、测试验证码、数据库、上传照片和 `.env` 均不得提交 Git。

新增页面在 `account/`，API、迁移及测试在 `server/`，OpenAPI 契约在 `docs/openapi.json`。开发默认 SQLite；生产模式要求 PostgreSQL、独立加密及学号摘要密钥、HTTPS 和 Secure Cookie。未采购任何资源。

## 原有纯前端原型

以下说明适用于 `dist/` 原型，本机开发服务通过 `/demo/` 访问。

纯 HTML CSS JavaScript，无构建依赖。使用 VS Code 打开本目录即可编辑。

## 本地预览

在 dist 目录启动任意静态 HTTP 服务。例如安装 Python 后运行：

    python3 -m http.server 5173 --directory dist

浏览器访问 http://localhost:5173 。

## 页面与交互

- 创建资料：三步录入、必填学生 ID 和 WhatsApp 及 Instagram、兴趣选择、自定义兴趣、资料预览。
- 发现同频：虚构人物搜索、收藏、个人资料。
- 兴趣匹配：按共同标签排序，邀请，模拟双方同意。
- 一起出发：桌游、吃饭、见面会，演示活动意向。
- 我的资料：编辑信息，控制国家和星座展示，本机草稿与清除。

没有真实注册、学校认证、服务端存储、AI、位置采集、消息、Instagram 或付款。
资料默认仅在内存。用户开启保存后，本机 localStorage 仅保存不含邮箱、学生 ID、联系方式与照片的草稿。
照片采用本机对象 URL 预览，不上传；头像独立，可额外选择最多 6 张生活照片，每张最多 2 MB。人物插画由 SVG 绘制，无真实人物照片。
字体可从 Google Fonts 加载；不可访问时使用系统字体。上线正式产品前重新评估第三方资源和数据处理。

PRODUCT.md 是产品范围依据，AGENTS.md 是后续开发约束。

## 用户信息 ORM 表（2026-11-07 建表记录，当前接入见下节）

根据当前前端字段新增 `campus.UserInformation` 模型，SQLite 表名为“用户信息”，位于 `.runtime/django.sqlite3`。表有 21 个字段：UUID 用户编号、邮箱、校园编号、昵称、年龄、国家地区、星座、专业、年级、个人介绍、兴趣列表、国家公开开关、星座公开开关、学生 ID、学号去重摘要、WhatsApp、Instagram、头像引用、生活照片引用、创建时间和更新时间。

学生 ID、WhatsApp、Instagram 使用版本化 Fernet 密文保存，沿用学生服务的私密密钥；学号通过校园范围的 HMAC 摘要去重。邮箱仅作为私密账号字段，不进入公开卡片。兴趣最多 20 项、每项 30 字；生活照片只存最多 6 个 UUID 引用，图片仍使用原有私有存储和鉴权流程。草稿允许不完整资料，年龄只校验 1–120，不自动批准年龄或在校资格。发布规则仍由原业务服务裁决。

迁移文件为 `django_project/campus/migrations/0001_user_information.py`，模型、字段和迁移代码一并提交。本机已执行以下结构迁移并核对表与迁移记录：

```sh
.venv/bin/python django_project/manage.py makemigrations campus --name user_information
.venv/bin/python django_project/manage.py migrate campus --noinput
.venv/bin/python django_project/manage.py showmigrations campus
```

这是建表的结构迁移，未导入旧学生记录，也未将前端读写切换到新表。现有学生数据仍在 `.runtime/django-campus/campus.sqlite3`，学生数据尚未迁入 Django ORM；新表不关联管理员账号，不在 SimpleUI 自动展示私密字段。后续数据回填和接口切换需要独立迁移、权限及回滚验证，不能用双写或复制数据库替代。实例保存会执行字段校验、归一化、加密和去重；不支持绕过这些步骤的批量写入或局部保存。

迁移前的 SQLite 备份保存在忽略提交的 `.runtime/backups/`，权限为仅本机用户可读写。已有管理员记录保持不变；备份和数据库均不得提交 Git。不要在有新数据后直接还原旧备份；回滚前先检查兼容性并保留对应密钥。

## 用户信息真实写入 API（当前）

前端“保存资料”已切换到 /api/v1/me/user-information：POST 首次新增返回 201，GET 读取本人，PATCH 修改返回 200。新增和修改的身份来自学生 Cookie 会话，不接受任意用户编号、邮箱、校园或照片归属。首次保存要求昵称、年龄及三个私密必填字段；重复新增、学号冲突、过期版本返回 409。详见 docs/USER_INFORMATION_API.md。

当前用户信息表增加 version，共 22 个字段。原生表和兼容 profiles/private_profiles、核验、照片引用使用同一数据库事务；失败整体回滚。学号变化触发重新核验，照片继续逐次鉴权，注销同时清理原生表。学生账号与管理员账号独立，不能用后台密码调用学生接口。

本机已备份两个 SQLite 库，执行 0002_student_service_tables、0003_user_information_version，并运行 import_student_data 将旧学生库只读导入 .runtime/django.sqlite3 的兼容表。重复导入相同数据不会增加记录；目标有差异时拒绝覆盖。旧库和图片密钥保留，旧资料需学生保存后才创建对应原生表记录。前端保存会真实落库，Navicat 刷新“用户信息”表即可查看。

本节取代上方建表时“尚未接管前端读写”的历史状态。本机邮箱仍为测试收件箱，未接真实 SMTP；原生表接入不代表学校身份核验、PostgreSQL 或生产部署已验收，线上 Sites 原型仍未替换。

## 前端结构与中英文切换（2026-11-13，阶段 0）

本次只调整前端结构和界面文字，没有改动任何后端接口、数据表或业务规则。

- `frontend/app/page.tsx` 只负责会话状态和页面切换；各功能拆分到 `frontend/features/`：auth（邮箱登录）、profile（资料编辑）、discover（发现同频）、safety（拉黑、举报、注销弹窗）、soon（筹备中页面）。通用组件在 `frontend/components/`。
- 界面文字集中在 `frontend/i18n/zh.ts` 与 `frontend/i18n/en.ts`。顶部按钮可切换中文 / English；`en.ts` 缺少任何字段时 TypeScript 检查会失败。新增或修改文字必须同时更新两个文件。
- 浏览器只在 localStorage 保存语言选择（`samewave-lang`），不保存凭证或资料。
- 星座仍以中文原值保存，英文界面仅在显示时翻译，已有数据不需要迁移。
- 导航增加“校园广场”和“聊天”，与“兴趣匹配”“一起出发”一样明确标为筹备中，不调用任何接口。
- 已知限制：服务端返回的错误提示仍是中文，英文界面下会显示中文错误；需要后端返回稳定错误码后再翻译，列入阶段 1。

## 学校邮箱规则与网页审核队列（2026-11-13，阶段 1 第一部分）

**学校邮箱规则。** 设置环境变量 `ALLOWED_EMAIL_DOMAINS=nottingham.edu.my` 后，只有该域名的邮箱可以获取验证码和登录，其他邮箱返回 403，且不会发送邮件。匹配为精确域名（不含子域名），可用逗号填写多个。`/api/v1/config` 返回 `allowed_email_domains`，登录页据此显示提示。未设置时不限制域名，仅用于本机配合 example.test 测试；正式环境必须设置。邮箱域名只限制谁能注册，不代表已通过在校核验。

**网页审核队列。** 管理后台新增 `/admin/moderation/`（SimpleUI 菜单“审核队列 Review”），用于处理在校核验、照片和举报，替代日常使用 `campus_operator` 命令：

- 仅 Django 超级管理员可访问；普通后台账号返回 403，学生会话无效。
- 核验列表显示昵称、年龄、邮箱和学生 ID（审核所需的最少信息），不显示 WhatsApp 和 Instagram。
- 待审核照片只通过需登录的后台地址显示，不缓存。
- 举报内容在页面上解密显示，数据库中仍为密文；可标记已处理或封禁被举报账号。
- 每次打开队列、查看照片和审核操作都以 `admin:用户名` 写入审计记录。
- 命令行工具保留作为备用。

`start-django.command` 现在默认设置 `MINIMUM_AGE=18` 和 `VERIFICATION_POLICY`，便于在本机完整测试核验和发布；环境中已有的值优先。年龄 18 岁为开发方建议值，产品负责人尚未最终确认。

尚未完成：后台管理员两步验证（MFA）仍是上线前门槛；服务端错误提示仍为中文。

## 兴趣匹配与喜欢（2026-11-16，阶段 2 第一部分）

“兴趣匹配”页面已接入真实数据，不再是筹备中页面。

- **推荐排序是规则，不是 AI。** `GET /api/v1/matches/suggestions` 按共同兴趣排序，越少人拥有的共同兴趣权重越高；每条推荐返回关联的共同兴趣（`shared_interests`、`rare_shared_interests`），不返回没有依据的契合度分数。国家和星座不参与排序。兴趣比较忽略大小写和多余空格。
- **喜欢是私密的。** `POST /api/v1/likes` 表示喜欢，`DELETE /api/v1/likes/{id}` 取消。对方喜欢回来之前，对方无法得知；双方都喜欢后出现在 `GET /api/v1/matches`。
- **不共享联系方式。** 互相喜欢后仍只显示公开资料；WhatsApp 和 Instagram 的共享要等聊天阶段的双向同意流程。
- **准入。** 查看推荐需已通过在校核验；表示喜欢需自己的资料已发布，且对方可见。每小时最多 100 次喜欢。
- **清理。** 拉黑会删除双方之间的喜欢；暂停展示期间从对方的列表中隐藏；注销立即删除全部相关喜欢，清理任务会再次核对。
- 数据保存在 Django ORM 新表 `campus_like`（迁移 `0004_likes`）。

已知限制：每次请求在内存中对全部已发布资料排序，适合校园规模；用户很多时需改为预先计算。私聊、活动、校园广场仍在筹备。

## 界面改版“黄昏校园”（2026-11-16）

学生端界面重新设计，功能和接口没有变化。

- **主题：** 黄昏时的校园——紫色夜空、珊瑚色地平线。珊瑚色只用于操作按钮，青柠色只表示“同频”（共同兴趣）。样式集中在 `frontend/app/globals.css`，开头是颜色、圆角、字体变量，改主题只需改这些变量。
- **兴趣轨道：** 匹配页顶部以“你”为中心显示推荐同学，共同兴趣越多离中心越近（2 个及以上在内圈，1 个在中圈，没有在外圈）；每圈人数有限，其余在下方列表。点击头像查看资料。动画遵循系统“减少动态效果”设置。
- **头像：** 没有照片时显示昵称首字和固定配色的圆形头像，不再显示大块空白封面。
- **字体：** 标题拉丁字母与数字使用自托管的 Fredoka（`@fontsource-variable/fredoka`，随前端构建打包，不请求第三方），中文使用系统字体。
- 参考了 Soul 的“星球”感觉，但配色、图形和布局均为本项目原创，没有使用其素材。

已用无头 Chrome 在桌面和手机宽度检查登录、资料、匹配和弹窗页面；未在实体手机和低性能设备上检查。管理后台界面未改。

## 私聊与联系方式共享（2026-11-16，阶段 2 第二部分）

“聊天”页面已接入真实数据。

- **谁能聊天：** 只有互相喜欢、且双方资料互相可见的两个人。取消喜欢、拉黑、暂停展示或核验过期后，对话立即对双方关闭（返回 404）。
- **接口：** `GET /api/v1/chats` 对话列表与未读数；`GET /api/v1/chats/{id}` 读取消息并标记已读（`after` 用于只取新消息）；`POST /api/v1/chats/{id}/messages` 发送，1–1000 字，每分钟最多 30 条。
- **消息加密保存：** 正文使用与私密资料相同的密钥加密后入库（表 `campus_message`），数据库中没有明文。
- **联系方式由本人决定：** `POST /api/v1/chats/{id}/contact` 让学生逐项选择是否向这位对象显示自己的 WhatsApp 或 Instagram，可随时取消；每次开启写入审计记录。匹配结束时双方的共享自动撤回，重新匹配后需要重新选择。
- **删除：** 注销账号会立即删除该账号参与的全部对话（包括对方发来的消息）、已读记录和共享记录，清理任务会再次核对。拉黑后消息保留在库中但双方都无法读取。
- **新消息：** 前端在对话打开时每 5 秒查询一次，不是即时推送；WebSocket 实时通道留待后续。
- 迁移为 `0005_chat`。

已知限制：没有推送通知和导航栏未读提示；负责人无法在后台查看聊天内容，举报仍依赖举报人填写的说明；未做 PostgreSQL 并发与容量验证。

## 校园广场（2026-11-16，阶段 3）

“校园广场”页面已接入真实数据，分为“动态”和“聊天室”两部分。

- **谁能看、谁能发：** 已通过在校核验的同校园学生可以阅读；发动态、评论、点赞和在聊天室发言需要自己的资料已发布，所以每条内容都有可见的作者（昵称和头像）。没有匿名发布。
- **动态：** 文字 1–500 字，可加最多 3 个兴趣标签；可点赞、评论（1–300 字）、删除自己的帖子和评论。接口为 `/api/v1/square/posts` 系列，新的在前，每页 20 条。暂不支持图片。
- **聊天室：** 全校一个公共聊天室，`/api/v1/square/room`，每条 1–300 字；前端每 5 秒查询新消息。清理任务会删除 30 天前的聊天室消息。
- **隐藏规则：** 被拉黑（任一方向）、暂停展示、失去核验资格或被封禁的人，其帖子、评论、点赞和聊天室发言对相关同学立即隐藏，点赞数和评论数也不再计入。
- **举报与删除：** 帖子可举报，举报进入负责人的审核队列并显示帖子原文；负责人可在 `/admin/moderation/` 点击“删除帖子 Remove post”，操作写入审计记录，帖子对所有人隐藏。
- **限流：** 每小时 10 条动态、60 条评论，聊天室每分钟 20 条。
- **注销：** 立即删除该账号的全部帖子、评论、点赞和聊天室发言。
- 数据在 Django ORM 新表（迁移 `0006_square`），公开内容以明文保存。

已知限制：评论和聊天室发言没有单独的举报按钮（可点作者头像举报该用户）；没有关键词过滤；聊天室不是即时推送。

## 部署准备（2026-11-16）

尚未部署，也没有创建任何云资源。本节记录为后续部署所做的代码准备和已验证的内容。

- **PostgreSQL：** 全部 Django 测试已在本机临时 PostgreSQL 16 上运行通过（69 项，其中 2 项仅适用于 SQLite 的旧库导入测试被跳过）。运行方式：`DJANGO_DATABASE_URL=postgresql://用户:密码@127.0.0.1:5432/库名 python django_project/manage.py test campus`。此过程发现并修复了一个只在 PostgreSQL 出现的问题：原生 SQL 中的字面量 `%` 需要转义。
- **gunicorn：** 生产依赖单独放在 `server/requirements-production.txt`，不影响本机开发环境。启动方式：`gunicorn --chdir django_project campus_backend.wsgi:application --bind 127.0.0.1:8001`。已在生产模式下用 gunicorn 连接 PostgreSQL 实测健康检查、配置接口、首页、HTTPS 跳转、非法 Host 拒绝和学校邮箱规则。
- **反向代理：** 设置 `DJANGO_BEHIND_PROXY=1` 后，应用信任自己代理写入的 `X-Forwarded-Proto`（判断 HTTPS）并取 `X-Forwarded-For` 最后一项作为限流用的客户端地址；未设置时忽略这两个请求头，客户端无法伪造。代理需原样传递 `Host`。
- **配置：** 全部通过环境变量；每个应用使用自己的目录、环境变量文件、端口和数据库，可与其他应用共用一台服务器。`.env.example` 列出了所需变量。密钥、数据库和上传照片不进入 Git。
- **照片：** 上传时已在服务端解码、重新编码并去除元数据。目前保存在本机私有目录；切换到对象存储（如 Azure Blob）需要先把 `server/core.py` 中直接读写文件的几处改为存储接口，尚未完成。

上线前仍需完成 docs/IMPLEMENTATION.md 中的门槛，尤其是真实邮件投递、对象存储、管理员两步验证、备份恢复和容量测试。

## 活动与见面（2026-11-16，阶段 4）

“一起出发”页面已接入真实数据。至此导航里的六个页面都是真实功能，不再有筹备中页面。

- **发起：** 已发布资料的同学可以发起公开活动：标题、类型（桌游、吃饭、见面会、运动、自习、其他）、时间、地点、人数上限（2–50，含发起人）和选填说明。时间须在现在之后、90 天之内；每天最多发起 5 个。
- **参加：** 其他已核验同学可加入，满员或已开始后不能加入；可以退出，发起人只能取消活动。加入时锁定活动记录，避免两人同时占最后一个名额。
- **群聊：** 每个活动有成员专属的群聊（`/api/v1/events/{id}/messages`），退出后不能再查看。
- **隐藏规则：** 发起人被拉黑、暂停、失去资格或封禁时，其活动对相关同学隐藏；被拉黑的成员仍占名额，但不显示姓名，其群聊发言也不显示。
- **不收费：** 没有任何支付功能；页面提示在校园公共场所见面、不要向陌生人转账。
- **清理：** 活动开始 3 小时后从列表消失，90 天后连同群聊由清理任务删除；注销账号立即删除其发起的活动、参加记录和群聊发言。
- 迁移为 `0007_events`。

**聊天开场白：** 新对话里会显示几句建议的开场白（优先基于双方的共同兴趣）。点击只是填入输入框，可以修改，不会自动发送。

已知限制：没有邀请制活动、候补名单和活动提醒；活动没有单独的举报按钮（可举报发起人）；群聊同样每 5 秒刷新。

## 从线上到线下（2026-11-16）

产品负责人说明了产品的目的：受社交媒体影响，很多同学不敢在现实中和陌生人交流。这个产品要做的是一座桥——先在线上用私密的“喜欢”和聊天降低开口的难度，再通过活动把认识带到线下。因此本次把匹配、聊天和活动连接起来：

- **活动的兴趣标签：** 发起活动时可从自己的兴趣中选最多 3 个标签。别人看到活动时，如果标签和自己的兴趣相同，会显示“和你的兴趣相同：……”。
- **你喜欢的人也会去：** 如果互相喜欢的对象参加了某个活动，活动卡片会提示。只显示已经互相喜欢的人；单方面的喜欢不会被透露。
- **在聊天里邀请参加活动：** 聊天输入框旁的按钮可选择一个即将开始的活动发给对方，显示为邀请卡片，对方可直接打开活动页面。只能邀请双方都能看到的活动；活动取消或结束后卡片显示“已结束或取消”。
- 接口变化：`POST /api/v1/events` 接受 `tags`；活动响应增加 `tags`、`shared_tags`、`matches_going`；`POST /api/v1/chats/{id}/messages` 可用 `{event_id}` 发送邀请，消息响应增加 `invite` 和 `event`。迁移为 `0008_event_tags_and_invites`。

## 附近的同学（2026-11-16，阶段 5 第一部分）

“发现同频”页面增加“附近”分页，帮助同学发现此刻就在校园里离自己不远的人。

隐私规则（由服务端执行并有测试）：

- **默认关闭。** 学生主动开启后才会请求浏览器定位；可随时关闭，关闭即删除数据库中的位置行。
- **不保存精确位置。** 每次开启时随机抽取一个偏移（每轴 0–199 米），本次开启期间不变，因此反复查询无法把它平均掉；位置加上偏移后归入约 200 米的格子，只保存格子编号和偏移，数据表没有经纬度字段。
- **只显示三档范围：** 500 米内、1 公里内、2 公里内；2 公里外的人不显示。不返回距离、坐标、格子或地图；同一档内的顺序与实际距离无关。
- **30 分钟过期，5 分钟一次。** 页面只在“附近”分页开着且页面可见时自动更新位置，最多每 5 分钟一次（服务器拒绝更快的更新，返回 429）；离开分页即停止，不在后台追踪。超过 30 分钟没有更新的位置不再显示，每小时的清理会删除它们。
- **服务器负担小。** 查附近只用一条带索引（`cell_lat, cell_lng, expires_at`）的查询，限定 2 公里方框，按距离取最多 50 人；有 600 名假用户同时开启的测试。
- **双向开启才可见。** 自己没开启时看不到任何人；拉黑、暂停、失去资格的人不显示。
- **仅限校园。** 位置在 `CAMPUS_CENTER`（默认 2.9438,101.8734，负责人 2026-11-21 按 Google 地图确认的校园点）半径 `CAMPUS_RADIUS_KM`（默认 3 公里）之外时不保存，并删除之前的记录。
- 接口：`GET /api/v1/nearby`、`POST /api/v1/nearby/presence`、`DELETE /api/v1/nearby/presence`；迁移 `0009_nearby`、`0010_nearby_cells_shift_index`。

浏览器只在 HTTPS（或本机 localhost）下允许定位，上线时必须使用 HTTPS。已知限制：定位来自浏览器，学生可以伪造自己的位置；网格和分档限制了由此能推算出的精度，但不能完全杜绝。

## 广场图片（2026-11-21）

动态最多 4 张、聊天室消息 1 张图片，可从手机相册或相机选择，发出后立即显示。服务器检查真实格式（JPEG、PNG、WebP），最多 8 MB，去除全部元数据（含 GPS），重新编码为约 1600 像素大图和 400 像素缩略图，经可替换的存储接口保存并纳入每日备份；只提供给已核验且能看到该内容的同学。图片随帖子、注销账号、30 天后的聊天室消息删除，负责人可在 /admin/moderation/ 删除被举报的图片。每人每小时 20 张、每天 60 张。接口：`POST /api/v1/square/pictures`、`GET /api/v1/square/pictures/{id}?size=thumb|full`、`POST /api/v1/square/room/{id}/report`。部署时确保反向代理对图片上传路径允许 9MB 请求（见 deploy/self-host/Caddyfile）。

## 广场视频（2026-12-09）

动态可以附带一个视频（与图片二选一），最长 60 秒、最大 50 MB，发布后立即显示。浏览器把视频分成每段最多 4 MB 上传（POST /api/v1/square/videos → …/chunk?offset= → …/complete），网络中断后从服务器已确认的位置继续。服务器用 ffprobe 检查真实格式（MP4、MOV、3GP、WebM、Matroska）、时长和分辨率（不超过 4K），然后排队；后台视频服务（manage.py campus_video_worker）逐个用 ffmpeg 转为 H.264/AAC MP4（长边最多 1280 像素、每秒最多 30 帧，应用手机的旋转方向），去除拍摄地点、设备和日期等全部元数据，并生成 JPEG 封面。文件经可替换的存储接口保存在 .runtime/django-campus/square-videos 和 square-video-posters。

播放只提供给能看到该动态的已核验同学，支持 Range 请求，每次最多返回 1 MB。视频随动态、账号注销或管理员删除一起删除；未发布的上传 2 小时后删除，孤立文件每小时清理。每人最多 2 个未发布的上传、每小时 5 个、每天 15 个。

## 简化注册（2026-12-10）

登录页只需学校邮箱和六位验证码。新账号登录时即在 verifications 表中进入 pending（从未申请过的旧账号下次登录时同样进入），出现在 /admin/moderation/ 的核验队列中，只显示邮箱。等待期间前端只显示“等待审核”页面（frontend/features/auth/WaitingView.tsx），可检查审核状态、在未通过或到期后重新申请（POST /api/v1/me/verification，无需学生 ID；资格有效时返回 409），或注销账号。审核通过后，发布只要求昵称和年龄（及照片审核），学生 ID、WhatsApp、Instagram 为选填，空值即删除。

