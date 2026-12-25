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
func (g *Gate) loadAssets() (assets, error) {
	a := assets{files: map[string]asset{}, redirects: map[string]string{}}
	for _, mount := range []struct{ dir, prefix string }{
		{g.WebRoot, "/web/"}, {g.MoonfinRoot, "/Moonfin/Web/"}, {g.LitefinRoot, "/litefin/"},
	} {
		if err := a.mount(mount.dir, mount.prefix); err != nil {
			a.close()
			return assets{}, err
		}
	}
	return a, nil
}

func (a *assets) mount(dir, prefix string) error {
	if dir == "" {
		return nil
	}
	root, err := openAssetRoot(dir)
	if err != nil {
		return err
	}
	a.roots = append(a.roots, root)
	if err := fs.WalkDir(root.FS(), ".", func(path string, d fs.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		return a.index(root, prefix, path, d)
	}); err != nil {
		return err
	}
	if _, ok := a.files[prefix+"index.html"]; !ok {
		return fmt.Errorf("missing verified client index")
	}
	a.registerRedirects(prefix)
	return nil
}

func openAssetRoot(dir string) (*os.Root, error) {
	if !filepath.IsAbs(dir) {
		return nil, fmt.Errorf("client root must be absolute")
	}
	resolved, err := filepath.EvalSymlinks(dir)
	if err != nil || resolved != filepath.Clean(dir) {
		return nil, fmt.Errorf("client root must be real and not a symlink")
	}
	return os.OpenRoot(dir)
}

func (a *assets) index(root *os.Root, prefix, path string, d fs.DirEntry) error {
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
}

func (a *assets) registerRedirects(prefix string) {
	a.redirects[strings.TrimSuffix(prefix, "/")] = prefix
	a.redirects[prefix] = prefix + "index.html"
	if prefix == "/web/" {
		a.redirects["/"] = "/web/"
	}
}

func (a *assets) serve(w http.ResponseWriter, r *http.Request) bool {
	if !validAssetRequest(r) {
		return false
	}
	p := r.URL.Path
	if to, ok := a.redirects[p]; ok && r.URL.EscapedPath() == p {
		redirectAsset(w, p, to)
		return true
	}
	f, ok := a.files[p]
	if !ok {
		return false
	}
	f.serve(w, r)
	return true
}

func validAssetRequest(r *http.Request) bool {
	if !readMethod(r.Method) {
		return false
	}
	raw := r.URL.EscapedPath()
	if !clean(r.URL.Path) || len(raw) > 4096 {
		return false
	}
	enc := strings.ToLower(raw)
	return !strings.Contains(enc, "%2f") && !strings.Contains(enc, "%5c") && !strings.Contains(enc, "%25")
}

func redirectAsset(w http.ResponseWriter, path, target string) {
	status := http.StatusFound
	if strings.HasSuffix(target, "/") && path != "/" {
		status = http.StatusPermanentRedirect
	}
	w.Header().Set("Location", target)
	w.WriteHeader(status)
}

func (f asset) serve(w http.ResponseWriter, r *http.Request) {
	file, err := f.root.Open(f.rel)
	if err != nil {
		w.WriteHeader(http.StatusNotFound)
		return
	}
	defer file.Close()
	info, err := file.Stat()
	if err != nil || !os.SameFile(info, f.info) || !info.Mode().IsRegular() {
		w.WriteHeader(http.StatusNotFound)
		return
	}
	if content := mime.TypeByExtension(filepath.Ext(f.rel)); content != "" {
		w.Header().Set("Content-Type", content)
	}
	if f.litefin {
		w.Header().Set("Cross-Origin-Opener-Policy", "same-origin")
		w.Header().Set("Cross-Origin-Embedder-Policy", "credentialless")
	}
	http.ServeContent(w, r, f.rel, info.ModTime(), file)
}
