"use client";

import { Eye, EyeOff, LogIn, UserPlus } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { Callout, Field, inputClasses } from "@/components/ui/primitives";
import { ApiError, api } from "@/lib/api";

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

/** Only allow redirects back into the dashboard (prevents open redirects via ?next=). */
function safeNext(value: string | null): string {
  return value && /^\/dashboard(\/[\w\-/]*)?$/.test(value) ? value : "/dashboard";
}

export function AuthForm({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState<{ email?: string; password?: string }>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const isRegister = mode === "register";

  function validate() {
    const next: typeof errors = {};
    if (!EMAIL.test(email.trim())) next.email = "Enter a valid email address.";
    if (isRegister && password.length < 8) next.password = "Use at least 8 characters.";
    if (!isRegister && !password) next.password = "Enter your password.";
    if (password.length > 128) next.password = "Use at most 128 characters.";
    setErrors(next);
    return Object.keys(next).length === 0;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);
    if (!validate() || loading) return;
    setLoading(true);
    try {
      await api(`/auth/${mode}`, { json: { email: email.trim(), password } });
      router.push(safeNext(params.get("next")));
    } catch (error) {
      if (error instanceof ApiError && error.status === 429) {
        setFormError(`Too many attempts. Please wait ${error.retryAfter ?? 60} seconds and try again.`);
      } else {
        setFormError(error instanceof ApiError ? error.message : "Something went wrong. Please try again.");
      }
      setLoading(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-5" aria-describedby={formError ? "form-error" : undefined}>
      {params.get("expired") === "1" && (
        <Callout tone="warning" title="Your session ended">
          Please log in again, or start a new demo session.
        </Callout>
      )}
      {formError && (
        <div id="form-error">
          <Callout tone="danger" role="alert" title={formError} />
        </div>
      )}
      <Field id="email" label="Email" error={errors.email}>
        <input
          id="email"
          type="email"
          autoComplete="email"
          className={inputClasses}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-invalid={!!errors.email}
          aria-describedby={errors.email ? "email-error" : undefined}
          required
        />
      </Field>
      <Field
        id="password"
        label="Password"
        error={errors.password}
        hint={isRegister ? "At least 8 characters. Stored only as an Argon2 hash." : undefined}
      >
        <div className="relative">
          <input
            id="password"
            type={showPassword ? "text" : "password"}
            autoComplete={isRegister ? "new-password" : "current-password"}
            className={`${inputClasses} pr-10`}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            aria-invalid={!!errors.password}
            aria-describedby={errors.password ? "password-error" : isRegister ? "password-hint" : undefined}
            required
          />
          <button
            type="button"
            onClick={() => setShowPassword((v) => !v)}
            className="absolute inset-y-0 right-0 flex w-10 items-center justify-center text-fg-subtle hover:text-fg"
            aria-label={showPassword ? "Hide password" : "Show password"}
            aria-pressed={showPassword}
          >
            {showPassword ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
          </button>
        </div>
      </Field>
      <Button
        type="submit"
        className="w-full"
        loading={loading}
        icon={isRegister ? <UserPlus className="size-4" aria-hidden /> : <LogIn className="size-4" aria-hidden />}
      >
        {isRegister ? "Create account" : "Log in"}
      </Button>
      <p className="text-center text-sm text-fg-muted">
        {isRegister ? "Already have an account? " : "New to OpsPilot? "}
        <Link href={isRegister ? "/login" : "/register"} className="font-medium text-accent underline underline-offset-4 hover:text-fg">
          {isRegister ? "Log in" : "Create an account"}
        </Link>
      </p>
    </form>
  );
}
