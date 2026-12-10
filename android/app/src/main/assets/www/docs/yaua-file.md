# .yaua 文件

`.yaua` 是一个放在**项目根目录**的 JSON 文件，用来记录「这个产品是谁、用什么身份登录」。
有了它，接入代码里不再出现 app_id、密钥、回调地址，只要调用一个函数。

## 文件内容

```json
{
  "name": "YiStarLine Notes",
  "code": "YLP-7K2M-9QRT-4WXZ",
  "redirect": "http://127.0.0.1:{port}/sso/callback",
  "scopes": ["profile"]
}
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 产品名，显示在授权页上 |
| `code` | 二选一 | 应用码（`YLP-…`），第一次授权不需要预先登记 |
| `app_id` | 二选一 | 应用 ID（`ylc_…`），已在开发者页登记过时更直接 |
| `secret` | 否 | 应用密钥（`ylsec_…`）。写进 `.yaua` 时**不要提交到仓库** |
| `redirect` | 否 | 回调地址，默认 `http://127.0.0.1:{port}/sso/callback`；`{port}` 会替换为实际端口 |
| `scopes` | 否 | 权限范围，默认 `["profile"]` |
| `base` | 否 | 服务地址，默认自动发现 8600–8629 |

## 怎么用

### Python（单文件库）

```python
import yaua

user = yaua.login()                 # 第一次：打开浏览器授权；之后返回缓存用户
print(user["display_name"])
```

`yaua.login()` 会：读取 `.yaua` → 自动发现服务 → 起本地回调服务 → 打开浏览器 → 等回调 → 兑换身份 → 写 `.yaua.cache`。

其它函数：`yaua.status()`、`yaua.whoami()`、`yaua.load()`。

### 网页

服务端读取 `.yaua` 后渲染一行脚本，或者直接把 `code` / `app_id` 填进 HTML：

```html
<script src="http://127.0.0.1:8600/yl-sso.js"
        data-yl-app-id="ylc_..."
        data-yl-exchange="/sso/exchange"></script>
<button data-yl-login>使用 YiStarLine 登录</button>
```

## 怎么得到这个文件

YiStarLine Account → 开发者 → 我的应用 → 选中应用 → **导出 .yaua**。

导出的文件里已经填好 `name`、`app_id`、`code`、`redirect`；`secret` 需要你手动补（密钥只在创建时显示过一次）。

## 缓存

登录结果写在同目录 `.yaua.cache`：

```json
{ "user": { "username": "yistar", "display_name": "Ystar" }, "access_token": "yla_…", "saved_at": 1796... }
```

`.yaua.cache` 含令牌，**请加入 `.gitignore`**。删除它即视为退出登录。

## 完整示例

[`examples/yaua-demo`](../examples/yaua-demo)：一个页面 + 一个 `.yaua`，代码里没有任何 app_id。
