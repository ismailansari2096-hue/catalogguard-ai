import React, { useEffect, useState } from 'react';
import { api } from '../api/client';

interface AuthEvidencePreviewProps {
  evidenceId: number;
  alt: string;
  mimeType?: string;
  className?: string;
}

export const AuthEvidencePreview: React.FC<AuthEvidencePreviewProps> = ({
  evidenceId,
  alt,
  mimeType = 'image/png',
  className = '',
}) => {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    setFailed(false);
    setBlobUrl(null);

    api
      .fetchEvidenceBlobUrl(evidenceId)
      .then((url) => {
        if (!active) {
          URL.revokeObjectURL(url);
          return;
        }
        createdUrl = url;
        setBlobUrl(url);
      })
      .catch(() => {
        if (active) setFailed(true);
      });

    return () => {
      active = false;
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [evidenceId]);

  if (failed) {
    return (
      <div className="text-xs text-rose-600 p-2 bg-rose-50 rounded border border-rose-200">
        Failed to load evidence preview.
      </div>
    );
  }

  if (!blobUrl) {
    return <div className={`animate-pulse bg-slate-100 rounded ${className}`} />;
  }

  if (mimeType.startsWith('image/')) {
    return <img src={blobUrl} alt={alt} className={className} />;
  }

  return <iframe src={blobUrl} title={alt} className={className} />;
};
