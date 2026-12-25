package jellyfingate

import (
	"fmt"
	"io/fs"
	"mime"
	"net/http"
	"os"
	"path/filepath"
	"strings"
)

// Only exact files present in an immutable operator-verified release are public.
// Never delegate an unknown static-looking path to a public upstream handler.
type asset struct {
	root    *os.Root
	rel     string
	info    fs.FileInfo
	litefin bool
}
type assets struct {
	files     map[string]asset
	redirects map[string]string
	roots     []*os.Root
}

func (a *assets) close() {
	for _, r := range a.roots {
		_ = r.Close()
	}
}
func (a *assets) mount(dir, prefix string) error {
	if dir == "" {
		return nil
	}
	if !filepath.IsAbs(dir) {
		return fmt.Errorf("client root must be absolute")
	}
	resolved, err := filepath.EvalSymlinks(dir)
	if err != nil || resolved != filepath.Clean(dir) {
		return fmt.Errorf("client root must be real and not a symlink")
	}
	root, err := os.OpenRoot(dir)
	if err != nil {
		return err
	}
	a.roots = append(a.roots, root)
	err = fs.WalkDir(root.FS(), ".", func(path string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if path == "." {
			return nil
		}
		if d.Type()&fs.ModeSymlink != 0 {
			return fmt.Errorf("symlink not allowed in asset tree")
		}
		if strings.HasPrefix(d.Name(), ".") {
			if d.IsDir() {
				return fs.SkipDir
			}
			return nil
		}
		if strings.ContainsAny(path, `\%`) || hasControl(path) {
			return fmt.Errorf("ambiguous static name")
		}
		if d.IsDir() {
			return nil
		}
		info, err := d.Info()
		if err != nil {
			return err
		}
		if !info.Mode().IsRegular() {
			return fmt.Errorf("non-file in asset tree")
		}
		a.files[prefix+path] = asset{root, path, info, prefix == "/litefin/"}
		return nil
	})
	if err != nil {
		return err
	}
	if _, ok := a.files[prefix+"index.html"]; !ok {
		return fmt.Errorf("missing verified client index")
	}
	a.redirects[strings.TrimSuffix(prefix, "/")] = prefix
	a.redirects[prefix] = prefix + "index.html"
	if prefix == "/web/" {
		a.redirects["/"] = "/web/"
	}
	return nil
}
func (a *assets) serve(w http.ResponseWriter, r *http.Request) bool {
	if !readMethod(r.Method) {
		return false
	}
	raw := r.URL.EscapedPath()
	p := r.URL.Path
	if !clean(p) || len(raw) > 4096 {
		return false
	}
	enc := strings.ToLower(raw)
	if strings.Contains(enc, "%2f") || strings.Contains(enc, "%5c") || strings.Contains(enc, "%25") {
		return false
	}
	if to, ok := a.redirects[p]; ok && raw == p {
		status := 302
		if strings.HasSuffix(to, "/") && p != "/" {
			status = 308
		}
		w.Header().Set("Location", to)
		w.WriteHeader(status)
		return true
	}
	f, ok := a.files[p]
	if !ok {
		return false
	}
	file, err := f.root.Open(f.rel)
	if err != nil {
		w.WriteHeader(404)
		return true
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !os.SameFile(info, f.info) || !info.Mode().IsRegular() {
		w.WriteHeader(404)
		return true
	}
	if content := mime.TypeByExtension(filepath.Ext(f.rel)); content != "" {
		w.Header().Set("Content-Type", content)
	}
	if f.litefin {
		w.Header().Set("Cross-Origin-Opener-Policy", "same-origin")
		w.Header().Set("Cross-Origin-Embedder-Policy", "credentialless")
	}
	http.ServeContent(w, r, f.rel, info.ModTime(), file)
	return true
}
