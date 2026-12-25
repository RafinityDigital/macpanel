# ADR 0001: Struktur repo dan arsitektur target

Status: diterima. Tanggal: 2026-11-18.

## Konteks
Repo tumbuh cepat dengan satu paket Go datar (`package main`, 58 berkas), berkas bernama menurut urutan pengerjaan (`ops2.go` ... `ops22.go`), CLI Python tanpa ekstensi dan tanpa tes, serta UI dengan halaman datar dan tipe API yang ditulis tangan. Gerbang kualitas hanya ada di kepala pengelola. Untuk jangka panjang dan kerja tim, struktur harus mengikuti **domain**, bukan urutan sejarah.

## Keputusan
1. **Go**: paket per domain di `internal/`, titik masuk tipis di `cmd/panel`. Tidak ada kode bisnis di `main`. Satu-satunya tempat SQL adalah paket `store`. Satu-satunya pintu ke perintah `lab` adalah paket `runner`.
2. **CLI**: paket Python `lab/` berisi `core/` (fungsi bersama) dan satu modul per domain di `cmd/`. Berkas entri tipis. Tes `pytest` di `cli/tests`.
3. **UI**: `app/` (shell, routing), `shared/` (komponen, API client, util), `features/<domain>/` (halaman, komponen, tipe). Tipe API dipusatkan.
4. **Gerbang**: `make check` (format, vet, golangci-lint, tes Go dengan `-race`, tsc, vitest, ruff, pytest, pemeriksaan rahasia). CI GitHub menjalankan gerbang yang sama. Pre-commit menjalankan pemeriksaan cepat.
5. **Dokumen**: sumber panduan pengguna ada di repo (`docs/guide`), arsitektur di `docs/architecture`, keputusan di `docs/adr`.
6. **Migrasi bertahap**, satu fase satu commit, setiap fase lulus gerbang penuh sebelum lanjut. Perilaku tidak berubah selama refactor; daftar tes baseline dibandingkan sebelum dan sesudah.

## Konsekuensi
- Biaya awal tinggi (memindahkan dan mengganti nama seluruh kode), tetapi riwayat git tetap terlacak lewat `git mv`.
- Simbol yang tadinya privat satu paket harus diekspor di batas domain. Batas itu sengaja dibuat sempit.
- Aturan ketergantungan: `domain/*` boleh memakai `core`, `store`, `runner`, `httpx`, `auth`; domain tidak saling mengimpor. `server` (akar komposisi) satu-satunya yang mengimpor semua domain.

## Status pelaksanaan
- Fase 1 (jaring pengaman): selesai. Makefile, CI, lint, pre-commit, pemeriksaan rahasia.
- Fase 2 (Go): selesai. Paket per domain di `internal/`, aturan lapisan dijaga `internal/archtest`.
- Fase 3 (CLI): selesai. Paket `cli/labcli`, 127 halaman bantuan identik dengan CLI lama (diverifikasi terhadap keluaran asli), pytest termasuk tes live.
- Fase 4 (UI): sebagian besar selesai. Kode per domain ada di `ui/src/features/`; folder `app/` dan `shared/` tidak jadi dibuat, kerangka dan komponen bersama tetap di `ui/src/`.
- Fase 5 (dokumen): selesai. Panduan di `docs/guide`, arsitektur di `docs/architecture`, keputusan di `docs/adr`.

## Yang berbeda dari keputusan awal
- Paket `runner` dan `httpx` tidak dibuat terpisah; keduanya menjadi bagian `internal/core`.
- Paket Python bernama `cli/labcli/` dengan modul datar, bukan `lab/core` dan `lab/cmd`.
- CI menjalankan tes UI, CLI, dan pemeriksaan rahasia di setiap push dan PR. Tes di runner macOS (Go dan CLI) berjalan otomatis hanya bila repo publik, jadi `make check` di Mac tetap menjadi gerbang utama.
