# PulseWatch Pro 交付说明 / License delivery

> 运营方模板：把 `<...>` 替换为实际值后，通过原订单渠道或 Issue 私密附件发送。
> Operator template. Replace `<...>` and send through the original order channel only.

- 订单号 / Order id：`<order-id>`
- 套餐 / Plan：`Pro · 月付 30 天` 或 `Pro · 年付 365 天`
- 绑定邮箱 / Bound email：`<you@example.com>`
- 到期时间 / Expires at：`<YYYY-MM-DD>`
- 激活码指纹 / Key fingerprint：`<sha256-first-16>`

激活码 / License key：

```
<pw1.xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx.xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx>
```

激活步骤：

1. 打开 <https://hook.kogasa.xyz>，用上面的绑定邮箱登录。
2. 控制台底部「Pro 激活」粘贴激活码并提交。
3. 看到配额变为 `50` 即成功。
4. 新建一个监控，按页面给出的 `curl` 示例 ping 一次，状态变为 `up` 即验收完成。

注意 / Notes：

- 激活码是客户凭据，请勿贴到公开 Issue、截图或代码仓库。
- 激活码离线校验，不依赖联网；到期后自动降级为免费 3 个监控位，已有监控不会被删除。
- 续费会签发新码，旧码自然到期；邮箱变更需重新签发。
- 本邮件/消息不会包含任何服务器密码或签名密钥；如收到此类索要，请拒绝并举报。
