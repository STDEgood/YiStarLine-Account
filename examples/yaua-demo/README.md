# .yaua 接入示例

一个页面 + 一个 `.yaua` 文件，没有别的。

```bat
cd examples\yaua-demo
python app.py
```

打开 http://127.0.0.1:5200/，点「使用 YiStarLine 登录」。

## 文件

| 文件 | 作用 |
| --- | --- |
| `.yaua` | 这个产品是谁、用什么身份登录（应用名 + 应用码 + 回调地址） |
| `app.py` | 一个页面，调用 `yaua.login()`，代码里没有任何 app_id / 密钥 |

## .yaua 怎么来

1. 打开 YiStarLine Account → 开发者 → 我的应用 → 选中应用 → **导出 .yaua**
2. 把导出的文件放到你的项目根目录
3. 代码里调用 `yaua.login()`（Python）或引入 `yl-sso.js`（网页）

应用码方式（`code`）第一次运行时会弹一次「首次使用此应用」确认，确认后本机自动登记；
用 `app_id` + `secret` 方式则直接走已登记应用的回调白名单。

登录结果缓存在同目录 `.yaua.cache`，记得把它写进 `.gitignore`。
