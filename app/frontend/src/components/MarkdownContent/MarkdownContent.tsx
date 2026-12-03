import { useState } from "react";
import ReactMarkdown, { type Options } from "react-markdown";
import remarkGfm from "remark-gfm";
import { PrismLight as SyntaxHighlighter } from "react-syntax-highlighter";
import bash from "react-syntax-highlighter/dist/esm/languages/prism/bash";
import css from "react-syntax-highlighter/dist/esm/languages/prism/css";
import javascript from "react-syntax-highlighter/dist/esm/languages/prism/javascript";
import json from "react-syntax-highlighter/dist/esm/languages/prism/json";
import markup from "react-syntax-highlighter/dist/esm/languages/prism/markup";
import powershell from "react-syntax-highlighter/dist/esm/languages/prism/powershell";
import python from "react-syntax-highlighter/dist/esm/languages/prism/python";
import sql from "react-syntax-highlighter/dist/esm/languages/prism/sql";
import typescript from "react-syntax-highlighter/dist/esm/languages/prism/typescript";
import yaml from "react-syntax-highlighter/dist/esm/languages/prism/yaml";
import { oneLight } from "react-syntax-highlighter/dist/esm/styles/prism";
import ContentCopyOutlinedIcon from "@mui/icons-material/ContentCopyOutlined";
import CheckOutlinedIcon from "@mui/icons-material/CheckOutlined";

import styles from "./MarkdownContent.module.css";

SyntaxHighlighter.registerLanguage("bash", bash);
SyntaxHighlighter.registerLanguage("css", css);
SyntaxHighlighter.registerLanguage("javascript", javascript);
SyntaxHighlighter.registerLanguage("json", json);
SyntaxHighlighter.registerLanguage("markup", markup);
SyntaxHighlighter.registerLanguage("powershell", powershell);
SyntaxHighlighter.registerLanguage("python", python);
SyntaxHighlighter.registerLanguage("sql", sql);
SyntaxHighlighter.registerLanguage("typescript", typescript);
SyntaxHighlighter.registerLanguage("yaml", yaml);

const LANGUAGE_ALIASES: Record<string, string> = {
    bash: "bash",
    sh: "bash",
    shell: "bash",
    zsh: "bash",
    console: "bash",
    powershell: "powershell",
    ps1: "powershell",
    python: "python",
    py: "python",
    javascript: "javascript",
    js: "javascript",
    jsx: "javascript",
    typescript: "typescript",
    ts: "typescript",
    tsx: "typescript",
    sql: "sql",
    json: "json",
    jsonc: "json",
    yaml: "yaml",
    yml: "yaml",
    html: "markup",
    xml: "markup",
    markup: "markup",
    css: "css"
};

const LANGUAGE_LABELS: Record<string, string> = {
    bash: "Bash",
    powershell: "PowerShell",
    python: "Python",
    javascript: "JavaScript",
    typescript: "TypeScript",
    sql: "SQL",
    json: "JSON",
    yaml: "YAML",
    markup: "HTML / XML",
    css: "CSS",
    text: "Plain text",
    plaintext: "Plain text",
    txt: "Plain text",
    log: "Log",
    ini: "INI",
    env: "Environment",
    config: "Config",
    conf: "Config"
};

async function copyText(value: string): Promise<void> {
    if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(value);
        return;
    }
    const textarea = document.createElement("textarea");
    textarea.value = value;
    textarea.style.position = "fixed";
    textarea.style.opacity = "0";
    document.body.appendChild(textarea);
    textarea.select();
    const copied = document.execCommand("copy");
    textarea.remove();
    if (!copied) throw new Error("Clipboard is unavailable");
}

function CodeBlock({ node: _node, className, children, ...props }: any) {
    const rawValue = String(children ?? "");
    const languageMatch = /(?:^|\s)language-([^\s]+)/i.exec(className ?? "");
    const declaredLanguage = String(languageMatch?.[1] ?? "").toLowerCase();
    const isBlock = Boolean(languageMatch) || rawValue.includes("\n");
    const [copied, setCopied] = useState(false);

    if (!isBlock) {
        return (
            <code className={`${styles.inlineCode} ${className ?? ""}`} {...props}>
                {children}
            </code>
        );
    }

    const value = rawValue.replace(/\n$/, "");
    const syntaxLanguage = LANGUAGE_ALIASES[declaredLanguage];
    const label = LANGUAGE_LABELS[syntaxLanguage || declaredLanguage] || declaredLanguage || "Code";

    const handleCopy = async () => {
        try {
            await copyText(value);
            setCopied(true);
            window.setTimeout(() => setCopied(false), 2000);
        } catch (error) {
            console.error("Unable to copy code block", error);
        }
    };

    return (
        <div className={styles.codeBlock}>
            <div className={styles.codeHeader}>
                <span className={styles.languageLabel}>{label}</span>
                <button
                    type="button"
                    className={styles.copyButton}
                    onClick={() => void handleCopy()}
                    aria-label={copied ? "Code copied" : `Copy ${label} code`}
                    title={copied ? "Copied" : "Copy code"}
                >
                    {copied ? <CheckOutlinedIcon fontSize="inherit" /> : <ContentCopyOutlinedIcon fontSize="inherit" />}
                    <span>{copied ? "Copied" : "Copy"}</span>
                </button>
            </div>
            {syntaxLanguage ? (
                <SyntaxHighlighter
                    language={syntaxLanguage}
                    style={oneLight}
                    PreTag="div"
                    customStyle={{ margin: 0, padding: "1rem", background: "transparent", fontSize: "0.875rem" }}
                    codeTagProps={{ style: { fontFamily: "var(--font-monospace, Consolas, 'Courier New', monospace)" } }}
                    wrapLongLines={false}
                >
                    {value}
                </SyntaxHighlighter>
            ) : (
                <pre className={styles.plainCode}>
                    <code>{value}</code>
                </pre>
            )}
        </div>
    );
}

export type MarkdownContentProps = Omit<Options, "children"> & {
    children: string;
};

export function MarkdownContent({ children, components, className, remarkPlugins, ...props }: MarkdownContentProps) {
    return (
        <ReactMarkdown
            {...props}
            className={`${styles.markdownContent} ${className ?? ""}`.trim()}
            remarkPlugins={remarkPlugins ?? [remarkGfm]}
            components={{
                a: ({ href, children: linkChildren, ...linkProps }: any) => {
                    const isExternal = /^https?:\/\//i.test(href ?? "");
                    return (
                        <a
                            {...linkProps}
                            href={href}
                            target={isExternal ? "_blank" : undefined}
                            rel={isExternal ? "noopener noreferrer" : undefined}
                        >
                            {linkChildren}
                        </a>
                    );
                },
                ...components,
                pre: ({ children: preChildren }: any) => <>{preChildren}</>,
                code: CodeBlock
            }}
        >
            {children}
        </ReactMarkdown>
    );
}
