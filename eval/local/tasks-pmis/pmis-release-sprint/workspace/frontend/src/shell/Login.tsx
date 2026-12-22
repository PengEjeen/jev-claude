import { useState } from "react";
import { api } from "../api";
import { Alert, Button, Card, Field } from "../ui";
import type { User } from "../types";

export default function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    try {
      onLogin(await api<User>("/api/auth/login", { method: "POST", body: { username, password } }));
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form onSubmit={submit}>
      <Card>
        <h1>Log in</h1>
        <Field label="Username" id="username"><input id="username" value={username} onChange={(e) => setUsername(e.target.value)} /></Field>
        <Field label="Password" id="password"><input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
        {error && <Alert>{error}</Alert>}
        <Button type="submit">Log in</Button>
      </Card>
    </form>
  );
}
