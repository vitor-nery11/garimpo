import { Ban, RotateCcw, X } from 'lucide-react';
import type { DismissedProspect } from '../../types/garimpo';

interface BlacklistModalProps {
  open: boolean;
  blacklist: DismissedProspect[];
  formatPhone: (phone: string) => string;
  onRestore: (id: string) => Promise<void>;
  onClose: () => void;
}

export function BlacklistModal({
  open,
  blacklist,
  formatPhone,
  onRestore,
  onClose,
}: BlacklistModalProps) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4">
      <div className="w-full max-w-lg rounded-lg bg-[#202020] border border-[#333333] shadow-2xl shadow-black/60 flex flex-col max-h-[80vh] overflow-hidden">
        <div className="px-4 py-3 border-b border-[#2B2B2B] flex items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Ban className="w-4 h-4 text-[#F19A96]" />
            <div>
              <h3 className="text-sm font-semibold text-[#EFEFEF]">
                Empresas descartadas ({blacklist.length})
              </h3>
              <p className="text-xs text-[#8A8985]">
                Estas empresas são ignoradas automaticamente nas próximas buscas.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar blacklist"
            className="p-1 rounded-md text-[#8A8985] hover:text-[#EFEFEF] hover:bg-white/[0.06] cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto divide-y divide-[#282828] bg-[#191919]">
          {blacklist.length === 0 ? (
            <div className="p-8 text-center text-xs text-[#7F7E7A]">
              Nenhuma empresa descartada ainda. Use o ícone{' '}
              <Ban className="w-3 h-3 inline mx-0.5" /> em qualquer linha da tabela para
              ocultá-la permanentemente.
            </div>
          ) : (
            blacklist.map((item) => (
              <div
                key={item.id}
                className="px-4 py-2.5 flex items-center justify-between gap-3"
              >
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-[#EFEFEF] truncate">
                    {item.companyName}
                  </div>
                  <div className="text-[11px] font-mono text-[#7F7E7A]">
                    {formatPhone(item.phone)}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => void onRestore(item.id)}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-white/[0.06] hover:bg-white/[0.11] text-[11px] text-[#DFDFDD] transition-colors cursor-pointer shrink-0"
                >
                  <RotateCcw className="w-3 h-3" />
                  Restaurar
                </button>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
