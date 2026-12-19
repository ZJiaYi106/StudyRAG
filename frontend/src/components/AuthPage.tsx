import { useState, type FormEvent } from "react";
import { register, login, setToken } from "../api/client";
import ChunkGuide from "./ChunkGuide";
import GlassStack from "./GlassStack";
import GlassTabs from "./GlassTabs";
import Icon from "./Icon";
import "../styles/auth.css";

interface Props { onAuthSuccess: () => void; }
type Tab = "login" | "register";

export default function AuthPage({ onAuthSuccess }: Props) {
  const [tab, setTab] = useState<Tab>("login");
  const [visible, setVisible] = useState(false);
  const signingIn = tab === "login";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (loading) return;
    if (!username.trim() || !password.trim()) { setError("请填写用户名和密码"); return; }
    if (tab === "register" && username.length < 2) { setError("用户名至少 2 个字符"); return; }
    if (tab === "register" && password.length < 4) { setError("密码至少 4 个字符"); return; }
    setLoading(true);
    try {
      const body = { username: username.trim(), password };
      const result = tab === "login" ? await login(body) : await register(body);
      setToken(result.access_token);
      onAuthSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : "操作失败，请重试");
    } finally {
      setLoading(false);
    }
  };

  return (
    <main className="auth-page">
      <section className="auth-showcase">
        <GlassStack />
        <h1>答案，来自你的资料<span className="ink-period" /></h1>
        <p>上传讲义、论文和笔记，提问时随时查阅引用原文。</p>
        <ChunkGuide slide />
      </section>
      <section className="auth-card" aria-labelledby="auth-title">
        <h2 id="auth-title" key={tab} className="swap-in">{signingIn ? "欢迎回来" : "创建账号"}</h2>
        <p>{signingIn ? "登录你的个人知识库" : "注册后即可上传资料，开始提问"}</p>
        <GlassTabs<Tab> value={tab} label="账号操作" className="auth-tabs" disabled={loading}
          options={[{value: "login", label: "登录"}, {value: "register", label: "注册"}]}
          onChange={next => { setTab(next); setError(null); setVisible(false); }} />
        <form onSubmit={handleSubmit} className="auth-form">
          <div className="auth-field">
            <label htmlFor="username">用户名</label>
            <div className="field-shell">
              <Icon name="user" />
              <input id="username" type="text" value={username} onChange={e => setUsername(e.target.value)}
                placeholder={signingIn ? "输入用户名" : "至少 2 个字符"} autoComplete="username" disabled={loading} />
            </div>
          </div>
          <div className="auth-field">
            <label htmlFor="password">密码</label>
            <div className="field-shell">
              <Icon name="lock" />
              <input id="password" type={visible ? "text" : "password"} value={password}
                onChange={e => setPassword(e.target.value)} placeholder={signingIn ? "输入密码" : "至少 4 个字符"}
                autoComplete={signingIn ? "current-password" : "new-password"} disabled={loading} />
              <button type="button" className="reveal" aria-label={visible ? "隐藏密码" : "显示密码"}
                onClick={() => setVisible(v => !v)}><Icon name={visible ? "hidden" : "eye"} /></button>
            </div>
          </div>
          {error && <p role="alert" className="upload-error">{error}</p>}
          <button type="submit" className="liquid primary auth-submit" disabled={loading} aria-busy={loading}>
            <span className="swap-in" key={loading ? "pending" : tab}>
              {loading ? "处理中…" : signingIn ? "登录" : "创建账号"}
            </span>
            {loading ? <span className="spinner" /> : <Icon name="arrow" size={19} />}
          </button>
        </form>
      </section>
    </main>
  );
}
