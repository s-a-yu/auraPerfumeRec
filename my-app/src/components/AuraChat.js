import React, { useEffect, useRef, useState } from 'react';
import Container from 'react-bootstrap/Container';
import { useAuth } from './hooks/AuthProvider';
import { Link } from 'react-router-dom';
import { apiFetch } from '../lib/api';
import GoogleButton from './GoogleButton';

const SUGGESTIONS = [
    'I love Baccarat Rouge 540. What else would I like?',
    'Something cozy for winter evenings',
    'A fresh, clean scent for the office in summer',
    'Help me find a date-night perfume',
];

const LAYER_LABELS = { top_notes: 'top', heart_notes: 'heart', base_notes: 'base', accords: 'accords' };

const colors = {
    ink: '#1a1a1a',
    text: '#2c3e50',
    muted: '#6b6b6b',
    accent: '#3d4f5c',
    accentDark: '#2c3d47',
    bubble: '#ffffff',
    userBubble: '#3d4f5c',
    chip: '#eef1f3',
    shared: '#e8f5e9',
    sharedText: '#2e7d32',
    border: '#e6e6e6',
};

// What we send back as conversation history: text only, plus the names we recommended,
// so the agent knows what it already suggested without resending tool transcripts.
function toHistory(messages) {
    return messages.map((m) => ({
        role: m.role,
        content: m.recommendations?.length
            ? `${m.content}\n\nRecommended: ${m.recommendations.map((r) => `${r.name} (${r.brand})`).join(', ')}`
            : m.content,
    }));
}

function SharedNotes({ rec }) {
    const layers = Object.entries(rec.shared || {});
    if (!rec.similar_to || layers.length === 0) return null;
    return (
        <div style={{ marginTop: 10, padding: '10px 12px', background: colors.shared, borderRadius: 10, fontSize: 13, color: colors.sharedText }}>
            <strong>Shares with {rec.similar_to}:</strong>{' '}
            {layers.map(([layer, notes]) => `${LAYER_LABELS[layer] || layer}: ${notes.join(', ')}`).join(' · ')}
        </div>
    );
}

function RecommendationCard({ rec, onSave, saved }) {
    const notes = [
        ['Top', rec.top_notes],
        ['Heart', rec.heart_notes],
        ['Base', rec.base_notes],
    ].filter(([, n]) => n && n.length);

    return (
        <div style={{ background: colors.bubble, border: `1px solid ${colors.border}`, borderRadius: 16, padding: '16px 18px', marginTop: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 12 }}>
                <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 18, fontWeight: 600, color: colors.text }}>{rec.name}</div>
                    <div style={{ fontSize: 14, color: colors.muted }}>
                        {rec.brand}
                        {rec.release_year ? ` · ${rec.release_year}` : ''}
                        {rec.gender ? ` · ${rec.gender === 'unisex' ? 'unisex' : `for ${rec.gender}`}` : ''}
                    </div>
                </div>
                <button
                    onClick={() => onSave(rec)}
                    disabled={saved}
                    style={{
                        flexShrink: 0, border: `1px solid ${colors.accent}`, background: saved ? colors.accent : 'transparent',
                        color: saved ? '#fff' : colors.accent, borderRadius: 999, padding: '6px 14px', fontSize: 13, cursor: saved ? 'default' : 'pointer',
                    }}
                >
                    {saved ? 'Saved' : 'Save'}
                </button>
            </div>

            <p style={{ margin: '10px 0 0', fontSize: 15, color: colors.text, lineHeight: 1.55 }}>{rec.reason}</p>
            <SharedNotes rec={rec} />

            <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 4 }}>
                {notes.map(([label, list]) => (
                    <div key={label} style={{ fontSize: 13, color: colors.muted }}>
                        <span style={{ fontWeight: 600, color: colors.text, display: 'inline-block', minWidth: 44 }}>{label}</span>
                        {list.join(', ')}
                    </div>
                ))}
                {rec.accords?.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 4 }}>
                        {rec.accords.map((a) => (
                            <span key={a} style={{ background: colors.chip, borderRadius: 999, padding: '2px 10px', fontSize: 12, color: colors.text }}>{a}</span>
                        ))}
                    </div>
                )}
            </div>
        </div>
    );
}

function AuraChat() {
    const { token } = useAuth();
    const [messages, setMessages] = useState([]);
    const [input, setInput] = useState('');
    const [loading, setLoading] = useState(false);
    const [error, setError] = useState('');
    const [savedIds, setSavedIds] = useState(new Set());
    const bottomRef = useRef(null);

    useEffect(() => {
        bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
    }, [messages, loading]);

    const shownIds = messages.flatMap((m) => (m.recommendations || []).map((r) => r.id));

    const send = async (text) => {
        const message = text.trim();
        if (!message || loading) return;
        setError('');
        setInput('');
        const history = toHistory(messages);
        setMessages((prev) => [...prev, { role: 'user', content: message }]);
        setLoading(true);
        try {
            const data = await apiFetch('/chat', {
                method: 'POST',
                token,
                body: { message, history, exclude_ids: shownIds },
            });
            setMessages((prev) => [...prev, { role: 'assistant', content: data.message, recommendations: data.recommendations }]);
        } catch (err) {
            setError(err.message || 'Something went wrong. Please try again.');
            // Put the message back so the user can retry without retyping it.
            setMessages((prev) => prev.slice(0, -1));
            setInput(message);
        } finally {
            setLoading(false);
        }
    };

    const save = async (rec) => {
        if (!token) {
            setError('Log in to save perfumes to your favorites.');
            return;
        }
        try {
            await apiFetch('/favorites', { method: 'POST', token, body: { perfume_id: rec.id } });
            setSavedIds((prev) => new Set(prev).add(rec.id));
        } catch (err) {
            setError(err.message);
        }
    };

    return (
        <section style={{ minHeight: '100vh', background: 'linear-gradient(135deg, #fafafa 0%, #f5f5f5 100%)', padding: '100px 16px 24px' }}>
            <Container style={{ maxWidth: 760, padding: 0 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', marginBottom: 8, gap: 12 }}>
                    <h1 style={{ fontSize: 40, fontWeight: 400, color: colors.ink, margin: 0, letterSpacing: '-1px', fontFamily: "'Bitter', serif" }}>
                        Ask Aura
                    </h1>
                    {messages.length > 0 && (
                        <button
                            onClick={() => { setMessages([]); setError(''); setSavedIds(new Set()); }}
                            disabled={loading}
                            style={{ background: 'none', border: 'none', color: colors.muted, fontSize: 14, cursor: 'pointer', textDecoration: 'underline' }}
                        >
                            Start over
                        </button>
                    )}
                </div>
                <p style={{ color: colors.muted, fontSize: 16, marginTop: 0, marginBottom: 24 }}>
                    Tell me about scents you love, a perfume you wear, or the mood and occasion. I'll suggest perfumes from our catalog of 24,000 and explain why.
                </p>

                {!token && (
                    <div style={{ background: '#fff', border: `1px solid ${colors.border}`, borderRadius: 20, padding: 24, maxWidth: 420 }}>
                        <p style={{ margin: '0 0 16px', color: colors.text, fontSize: 16 }}>Sign in to chat with Aura. It's free.</p>
                        <GoogleButton returnTo="/chat" />
                        <p style={{ fontSize: 14, color: colors.muted, margin: '16px 0 0' }}>
                            Or <Link to="/login">log in with email</Link>
                        </p>
                    </div>
                )}

                {token && messages.length === 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginBottom: 24 }}>
                        {SUGGESTIONS.map((s) => (
                            <button
                                key={s}
                                onClick={() => send(s)}
                                style={{ background: '#fff', border: `1px solid ${colors.border}`, borderRadius: 999, padding: '8px 14px', fontSize: 14, color: colors.text, cursor: 'pointer' }}
                            >
                                {s}
                            </button>
                        ))}
                    </div>
                )}

                <div style={{ display: 'flex', flexDirection: 'column', gap: 16, marginBottom: 16 }}>
                    {messages.map((m, i) => (
                        <div key={i} style={{ alignSelf: m.role === 'user' ? 'flex-end' : 'stretch', maxWidth: m.role === 'user' ? '85%' : '100%' }}>
                            <div
                                style={{
                                    background: m.role === 'user' ? colors.userBubble : 'transparent',
                                    color: m.role === 'user' ? '#fff' : colors.text,
                                    borderRadius: 18,
                                    padding: m.role === 'user' ? '10px 16px' : '0 2px',
                                    fontSize: 16,
                                    lineHeight: 1.55,
                                    whiteSpace: 'pre-wrap',
                                }}
                            >
                                {m.content}
                            </div>
                            {(m.recommendations || []).map((rec) => (
                                <RecommendationCard key={rec.id} rec={rec} onSave={save} saved={savedIds.has(rec.id)} />
                            ))}
                        </div>
                    ))}
                    {loading && <div style={{ color: colors.muted, fontSize: 15, fontStyle: 'italic' }}>Aura is thinking…</div>}
                    <div ref={bottomRef} />
                </div>

                {error && (
                    <div role="alert" style={{ marginBottom: 12, padding: '12px 16px', background: '#ffebee', borderRadius: 12, color: '#c62828', fontSize: 14 }}>
                        {error}
                    </div>
                )}

                {token && <form
                    onSubmit={(e) => { e.preventDefault(); send(input); }}
                    style={{ position: 'sticky', bottom: 16, display: 'flex', gap: 8, background: '#fff', border: `1px solid ${colors.border}`, borderRadius: 999, padding: 6, boxShadow: '0 4px 16px rgba(0,0,0,0.06)' }}
                >
                    <input
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        placeholder={messages.length ? 'Reply to Aura…' : 'e.g. warm and sweet, but not too sugary'}
                        maxLength={1000}
                        disabled={loading}
                        aria-label="Message Aura"
                        style={{ flex: 1, minWidth: 0, border: 'none', outline: 'none', padding: '10px 14px', fontSize: 16, background: 'transparent' }}
                    />
                    <button
                        type="submit"
                        disabled={loading || !input.trim()}
                        style={{
                            border: 'none', borderRadius: 999, padding: '10px 20px', fontSize: 15, color: '#fff',
                            background: loading || !input.trim() ? '#95a5a6' : colors.accent, cursor: loading || !input.trim() ? 'default' : 'pointer',
                        }}
                    >
                        Send
                    </button>
                </form>}
            </Container>
        </section>
    );
}

export default AuraChat;
