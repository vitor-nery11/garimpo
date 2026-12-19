import { useEffect, useState } from 'react';
import {
  BellRing,
  CheckCircle2,
  Download,
  Eye,
  EyeOff,
  HardDrive,
  KeyRound,
  LogOut,
  QrCode,
  RefreshCw,
  Save,
  Smartphone,
} from 'lucide-react';
import { useGarimpo } from '../context/GarimpoContext';
import { garimpoApi } from '../services/api';
import type { ConnectionConfig } from '../types/garimpo';

function QrCodeMock({ seed }: { seed: number }) {
  const size = 21;
  const cells: Array<{ x: number; y: number }> = [];

  const isFinder = (r: number, c: number) =>
    (r < 7 && c < 7) || (r < 7 && c >= size - 7) || (r >= size - 7 && c < 7);

  for (let r = 0; r < size; r += 1) {
    for (let c = 0; c < size; c += 1) {
      if (isFinder(r, c)) {
        const localR = r >= size - 7 ? r - (size - 7) : r;
        const localC = c >= size - 7 ? c - (size - 7) : c;
        const border =
          localR === 0 ||
          localR === 6 ||
          localC === 0 ||
          localC === 6 ||
          (localR >= 2 && localR <= 4 && localC >= 2 && localC <= 4);
        if (border) cells.push({ x: c, y: r });
      } else {
        const hash = (r * 31 + c * 17 + seed * 13) % 7;
        if (hash === 0 || hash === 2 || hash === 5) {
          cells.push({ x: c, y: r });
        }
      }
    }
  }

  return (
    <svg
      viewBox={`0 0 ${size + 2} ${size + 2}`}
      className="w-40 h-40 bg-white rounded-md p-2"
      role="img"
      aria-label="QR Code para pareamento do WhatsApp"
    >
      {cells.map((cell, idx) => (
        <rect
          key={idx}
          x={cell.x + 1}
          y={cell.y + 1}
          width={0.92}
          height={0.92}
          rx={0.12}
          fill="#191919"
        />
      ))}
    </svg>
  );
}

export function ConnectionsPage() {
  const {
    backendMode,
    connectionConfig,
    updateConnectionConfig,
    toggleWhatsappConnection,
    requestWhatsappQrCode,
    refreshWhatsappStatus,
    sendTestAlert,
  } = useGarimpo();

  const [form, setForm] = useState<ConnectionConfig>(connectionConfig);
  const [isDirty, setIsDirty] = useState(false);
  const [isTestingAlert, setIsTestingAlert] = useState(false);
  const [isBackingUp, setIsBackingUp] = useState(false);
  const [backupMessage, setBackupMessage] = useState<string | null>(null);
  const [showSearchKey, setShowSearchKey] = useState(false);
  const [showAiKey, setShowAiKey] = useState(false);
  const [qrSeed, setQrSeed] = useState(1);

  useEffect(() => {
    if (!isDirty) {
      setForm(connectionConfig);
    }
  }, [connectionConfig, isDirty]);

  const updateForm = (patch: Partial<ConnectionConfig>) => {
    setIsDirty(true);
    setForm((prev) => ({ ...prev, ...patch }));
  };

  const qrSrc = connectionConfig.whatsappQrBase64
    ? connectionConfig.whatsappQrBase64.startsWith('data:image')
      ? connectionConfig.whatsappQrBase64
      : `data:image/png;base64,${connectionConfig.whatsappQrBase64}`
    : null;

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault();
    setIsDirty(false);
    updateConnectionConfig({
      ...form,
      whatsappConnected: connectionConfig.whatsappConnected,
      lastSyncAt: connectionConfig.lastSyncAt,
    });
  };

  const handleTestAlert = async () => {
    setIsTestingAlert(true);
    try {
      await sendTestAlert(form.alertPhone);
    } finally {
      setIsTestingAlert(false);
    }
  };

  const handleDownloadBackup = async () => {
    setIsBackingUp(true);
    setBackupMessage(null);
    try {
      if (backendMode === 'api') {
        const { filename, blob } = await garimpoApi.downloadSystemBackup();
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
        setBackupMessage(`Backup baixado: ${filename}`);
      } else {
        const demoPayload = JSON.stringify(
          {
            exported_at: new Date().toISOString(),
            mode: 'demo',
            storage: { ...localStorage },
          },
          null,
          2
        );
        const blob = new Blob([demoPayload], { type: 'application/json' });
        const filename = `garimpo_demo_backup_${new Date().toISOString().slice(0, 10)}.json`;
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
        setBackupMessage(`Backup demo baixado: ${filename}`);
      }
    } catch (err) {
      setBackupMessage(
        err instanceof Error ? err.message : 'Erro ao gerar backup.'
      );
    } finally {
      setIsBackingUp(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="pb-5 border-b border-[#2B2B2B]">
        <h2 className="text-[26px] font-semibold tracking-[-0.02em] text-[#EFEFEF] leading-tight">
          Conexões & Alertas
        </h2>
        <p className="text-[13.5px] text-[#9B9A97] mt-1">
          Pareamento do WhatsApp de prospecção, alertas pessoais e chaves de API.
        </p>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        {/* Left: WhatsApp Status */}
        <div className="xl:col-span-5 rounded-lg bg-[#202020] border border-[#2C2C2C] p-5 flex flex-col justify-between gap-5">
          <div className="space-y-4">
            <div className="flex items-center justify-between gap-3 pb-3 border-b border-[#2B2B2B]">
              <div className="flex items-center gap-2.5">
                {connectionConfig.whatsappConnected ? (
                  <Smartphone className="w-4 h-4 text-[#7CC49A] shrink-0" />
                ) : (
                  <QrCode className="w-4 h-4 text-[#F19A96] shrink-0" />
                )}
                <div>
                  <h3 className="text-sm font-semibold text-[#EFEFEF]">
                    Sessão WhatsApp
                  </h3>
                  <p className="text-xs text-[#8A8985]">
                    Instância dedicada para disparos e IA
                  </p>
                </div>
              </div>

              <span
                className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[11px] font-medium ${
                  connectionConfig.whatsappConnected
                    ? 'bg-[#1F3329] text-[#7CC49A]'
                    : 'bg-[#3B2322] text-[#F19A96]'
                }`}
              >
                <span
                  className={`w-1.5 h-1.5 rounded-full ${
                    connectionConfig.whatsappConnected ? 'bg-[#4DAB9A]' : 'bg-[#E16F64]'
                  }`}
                />
                {connectionConfig.whatsappConnected ? 'Conectado' : 'Desconectado'}
              </span>
            </div>

            {connectionConfig.whatsappConnected ? (
              <div className="rounded-md bg-[#191919] border border-[#2B2B2B] p-4 space-y-3">
                <div className="flex items-center gap-2 text-[#7CC49A] text-xs font-medium">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Sessão ativa e pronta para disparo
                </div>
                <div className="space-y-2 text-xs text-[#B4B4B2]">
                  <div className="flex justify-between gap-2">
                    <span className="text-[#7F7E7A]">Número / instância</span>
                    <span className="font-mono text-[#EFEFEF]">
                      {connectionConfig.whatsappPhone}
                    </span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#7F7E7A]">Dispositivo</span>
                    <span>{connectionConfig.whatsappDeviceName}</span>
                  </div>
                  <div className="flex justify-between gap-2">
                    <span className="text-[#7F7E7A]">Sincronização</span>
                    <span className="font-mono text-[#7CC49A]">
                      {connectionConfig.lastSyncAt}
                    </span>
                  </div>
                </div>
              </div>
            ) : (
              <div className="rounded-md bg-[#191919] border border-[#2B2B2B] p-5 flex flex-col items-center text-center gap-3">
                {qrSrc ? (
                  <img
                    src={qrSrc}
                    alt="QR Code WhatsApp Evolution API"
                    className="w-40 h-40 bg-white rounded-md p-2 object-contain"
                  />
                ) : (
                  <QrCodeMock seed={qrSeed} />
                )}
                <div className="space-y-1">
                  <p className="text-xs font-medium text-[#EFEFEF]">
                    {qrSrc
                      ? 'Escaneie no WhatsApp → Aparelhos Conectados'
                      : backendMode === 'api'
                        ? 'Clique em "Gerar QR Code" para conectar'
                        : 'Escaneie no WhatsApp → Aparelhos Conectados (Modo Demo)'}
                  </p>
                  <p className="text-[11px] text-[#7F7E7A]">
                    Use um chip dedicado para proteger seu número pessoal.
                  </p>
                </div>
              </div>
            )}
          </div>

          <div className="flex flex-wrap gap-2 pt-3 border-t border-[#2B2B2B]">
            {connectionConfig.whatsappConnected ? (
              <>
                <button
                  type="button"
                  onClick={() => {
                    setQrSeed((s) => s + 1);
                    toggleWhatsappConnection(false);
                  }}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md bg-[#3B2322] hover:bg-[#492B2A] text-[#F19A96] text-xs font-medium transition-colors cursor-pointer"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  Desconectar
                </button>
                <button
                  type="button"
                  onClick={() => void refreshWhatsappStatus()}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md bg-white/[0.06] hover:bg-white/[0.11] text-[#EFEFEF] text-xs font-medium transition-colors cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  Verificar sessão
                </button>
              </>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => {
                    if (backendMode === 'api') {
                      void requestWhatsappQrCode();
                    } else {
                      setQrSeed((s) => s + 1);
                    }
                  }}
                  className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md bg-white/[0.06] hover:bg-white/[0.11] text-[#EFEFEF] text-xs font-medium transition-colors cursor-pointer"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  {backendMode === 'api' ? 'Gerar QR Code' : 'Novo QR Code'}
                </button>
                {backendMode === 'api' ? (
                  <button
                    type="button"
                    onClick={() => void refreshWhatsappStatus()}
                    className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] text-xs font-medium transition-colors cursor-pointer"
                  >
                    Verificar pareamento
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => toggleWhatsappConnection(true)}
                    className="flex-1 inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] text-xs font-medium transition-colors cursor-pointer"
                  >
                    Simular pareamento
                  </button>
                )}
              </>
            )}
          </div>
        </div>

        {/* Right: Alert Phone + API Keys */}
        <form
          onSubmit={handleSave}
          className="xl:col-span-7 space-y-6 rounded-lg bg-[#202020] border border-[#2C2C2C] p-5"
        >
          {/* Alert Phone */}
          <div className="space-y-3 pb-5 border-b border-[#2B2B2B]">
            <div className="flex items-center gap-2.5">
              <BellRing className="w-4 h-4 text-[#E9B96E] shrink-0" />
              <div>
                <h3 className="text-sm font-semibold text-[#EFEFEF]">
                  Telefone de alerta pessoal
                </h3>
                <p className="text-xs text-[#8A8985]">
                  Receba aviso imediato no WhatsApp quando um lead esquentar.
                </p>
              </div>
            </div>

            <div className="flex flex-col sm:flex-row gap-2 pt-1">
              <input
                type="text"
                value={form.alertPhone}
                onChange={(e) => updateForm({ alertPhone: e.target.value })}
                placeholder="Ex: 5573988323477"
                className="flex-1 px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
              />
              <button
                type="button"
                disabled={isTestingAlert}
                onClick={() => void handleTestAlert()}
                className="px-3.5 py-2 rounded-md bg-[#392E1E] hover:bg-[#473924] disabled:opacity-50 text-[#E9B96E] text-xs font-medium transition-colors cursor-pointer shrink-0"
              >
                {isTestingAlert ? 'Enviando...' : 'Enviar teste'}
              </button>
            </div>
          </div>

          {/* API Keys */}
          <div className="space-y-4">
            <div className="flex items-center gap-2.5">
              <KeyRound className="w-4 h-4 text-[#7BB5E8] shrink-0" />
              <div>
                <h3 className="text-sm font-semibold text-[#EFEFEF]">Chaves de API</h3>
                <p className="text-xs text-[#8A8985]">
                  Provedor de busca de empresas e modelo de atendimento IA.
                </p>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
              <div className="sm:col-span-4 space-y-1">
                <label className="block text-xs text-[#9B9A97]">Motor de busca</label>
                <select
                  value={form.searchProvider}
                  onChange={(e) =>
                    updateForm({
                      searchProvider: e.target.value as
                        | 'playwright'
                        | 'google_places'
                        | 'serper',
                    })
                  }
                  className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                >
                  <option value="playwright">Playwright (Maps grátis)</option>
                  <option value="google_places">Google Places API</option>
                  <option value="serper">Serper.dev (Maps)</option>
                </select>
              </div>

              <div className="sm:col-span-8 space-y-1">
                <label className="block text-xs text-[#9B9A97]">
                  {form.searchProvider === 'playwright'
                    ? 'API Key (dispensada no Playwright)'
                    : 'API Key (Google Places / Serper)'}
                </label>
                <div className="relative">
                  <input
                    type={showSearchKey ? 'text' : 'password'}
                    value={form.searchApiKey}
                    disabled={form.searchProvider === 'playwright'}
                    onChange={(e) => updateForm({ searchApiKey: e.target.value })}
                    placeholder={
                      form.searchProvider === 'playwright'
                        ? 'Sem necessidade de chave no modo Playwright'
                        : 'Cole sua chave de busca...'
                    }
                    className="w-full pl-3 pr-9 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252] disabled:opacity-50 disabled:cursor-not-allowed"
                  />
                  <button
                    type="button"
                    disabled={form.searchProvider === 'playwright'}
                    onClick={() => setShowSearchKey((v) => !v)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#7F7E7A] hover:text-[#EFEFEF] cursor-pointer disabled:opacity-40"
                    aria-label="Alternar visibilidade da chave de busca"
                  >
                    {showSearchKey ? (
                      <EyeOff className="w-4 h-4" />
                    ) : (
                      <Eye className="w-4 h-4" />
                    )}
                  </button>
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-12 gap-3">
              <div className="sm:col-span-4 space-y-1">
                <label className="block text-xs text-[#9B9A97]">Modelo de IA</label>
                <select
                  value={form.aiProvider}
                  onChange={(e) =>
                    updateForm({
                      aiProvider: e.target.value as 'openai' | 'gemini' | 'groq',
                    })
                  }
                  className="w-full px-3 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] text-[#EFEFEF] focus:outline-none focus:border-[#525252]"
                >
                  <option value="openai">OpenAI (GPT-4o)</option>
                  <option value="gemini">Google Gemini</option>
                  <option value="groq">Groq (GPT-OSS / Qwen3)</option>
                </select>
              </div>

              <div className="sm:col-span-8 space-y-1">
                <label className="block text-xs text-[#9B9A97]">
                  API Key (OpenAI / Gemini / Groq)
                </label>
                <div className="relative">
                  <input
                    type={showAiKey ? 'text' : 'password'}
                    value={form.aiApiKey}
                    onChange={(e) => updateForm({ aiApiKey: e.target.value })}
                    placeholder="Cole sua chave de IA..."
                    className="w-full pl-3 pr-9 py-2 rounded-md bg-[#191919] border border-[#2F2F2F] text-[13px] font-mono text-[#EFEFEF] placeholder:text-[#6F6E69] focus:outline-none focus:border-[#525252]"
                  />
                  <button
                    type="button"
                    onClick={() => setShowAiKey((v) => !v)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#7F7E7A] hover:text-[#EFEFEF] cursor-pointer"
                    aria-label="Alternar visibilidade da chave de IA"
                  >
                    {showAiKey ? (
                      <EyeOff className="w-4 h-4" />
                    ) : (
                      <Eye className="w-4 h-4" />
                    )}
                  </button>
                </div>
              </div>
            </div>
          </div>

          <div className="pt-2 flex justify-end">
            <button
              type="submit"
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-[#EBEBEB] hover:bg-white text-[#191919] font-medium text-xs transition-colors cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" />
              Salvar conexões
            </button>
          </div>
        </form>
      </div>

      <section className="rounded-lg bg-[#202020] border border-[#2C2C2C] p-5 space-y-3">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <HardDrive className="w-4 h-4 text-[#9B9A97] shrink-0" />
              <h2 className="text-sm font-semibold text-[#EFEFEF]">
                Backup do Sistema
              </h2>
            </div>
            <p className="text-xs text-[#8A8985]">
              Backup automático agendado todos os dias às 23:00 para o Google
              Drive. Você também pode baixar uma cópia manual agora.
            </p>
          </div>
          <button
            type="button"
            onClick={handleDownloadBackup}
            disabled={isBackingUp}
            className="inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-md bg-[#2A2A2A] hover:bg-[#333333] border border-[#3A3A3A] text-[#EFEFEF] font-medium text-xs transition-colors cursor-pointer disabled:opacity-50 shrink-0"
          >
            <Download className="w-3.5 h-3.5" />
            {isBackingUp ? 'Gerando backup...' : 'Fazer Backup Agora'}
          </button>
        </div>
        {backupMessage && (
          <p className="text-xs text-[#9B9A97]">{backupMessage}</p>
        )}
      </section>
    </div>
  );
}
