import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

/**
 * BUYORA Interactive 3D Product Viewer (Three.js + GLTFLoader + OrbitControls)
 *
 * Strictly user-controlled rotation & zoom:
 * - Zero automatic rotation (controls.autoRotate = false ALWAYS)
 * - Mouse drag (all angles) + Mobile touch drag & pinch-to-zoom
 * - Explicit Zoom In, Zoom Out, and Reset View controls
 * - Studio PBR lighting + RoomEnvironment reflections + subtle contact grounding
 * - Software-WebGL guard + on-demand rendering + complete GPU resource cleanup
 */

function detectSoftwareWebGL(): boolean {
  try {
    const canvas = document.createElement('canvas');
    const gl = canvas.getContext('webgl2') || canvas.getContext('webgl');
    if (!gl) return true;
    const ext = gl.getExtension('WEBGL_debug_renderer_info');
    const param = ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER;
    const gpu = String(gl.getParameter(param) || '');
    const lose = gl.getExtension('WEBGL_lose_context');
    if (lose) lose.loseContext();
    return /SwiftShader|llvmpipe|softpipe|Software|Basic Render/i.test(gpu);
  } catch {
    return true;
  }
}

export interface Buyora3DViewerOptions {
  container: HTMLElement;
  glbUrl: string;
  backgroundColor?: number;
  onLoadStart?: () => void;
  onProgress?: (percent: number) => void;
  onLoadSuccess?: () => void;
  onLoadError?: (message: string) => void;
}

export class Buyora3DViewerInstance {
  private container: HTMLElement;
  private renderer: THREE.WebGLRenderer;
  private scene: THREE.Scene;
  private camera: THREE.PerspectiveCamera;
  private controls: OrbitControls;
  private envRT: THREE.WebGLRenderTarget | null = null;
  private modelGroup: THREE.Group | null = null;
  private resizeObserver: ResizeObserver | null = null;
  private isSoftwareGl: boolean;
  private disposed = false;

  // On-demand render scheduler state
  private frameId = 0;
  private renderBusy = false;
  private renderDirty = false;
  private dampingFramesLeft = 0;

  // Initial camera framing for Reset View
  private defaultCameraPos = new THREE.Vector3(0, 0.85, 2.8);
  private defaultTarget = new THREE.Vector3(0, 0, 0);

  // Reusable vectors (zero GC in render/zoom handlers)
  private readonly _offset = new THREE.Vector3();

  constructor(options: Buyora3DViewerOptions) {
    this.container = options.container;
    this.isSoftwareGl = detectSoftwareWebGL();

    // Clear container safely
    while (this.container.firstChild) {
      this.container.removeChild(this.container.firstChild);
    }

    const width = Math.max(240, this.container.clientWidth || 640);
    const height = Math.max(240, this.container.clientHeight || 420);

    // 1. Renderer with modern PBR color pipeline & software-WebGL guard
    this.renderer = new THREE.WebGLRenderer({
      antialias: !this.isSoftwareGl,
      alpha: false,
      powerPreference: 'high-performance',
    });
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.12;
    this.renderer.setPixelRatio(
      this.isSoftwareGl ? 1 : Math.min(window.devicePixelRatio || 1, 2)
    );
    this.renderer.setSize(width, height, false);
    this.renderer.shadowMap.enabled = !this.isSoftwareGl;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.domElement.style.width = '100%';
    this.renderer.domElement.style.height = '100%';
    this.renderer.domElement.style.display = 'block';
    this.renderer.domElement.style.touchAction = 'none';
    this.renderer.domElement.style.cursor = 'grab';
    this.container.appendChild(this.renderer.domElement);

    // 2. Scene & Studio Environment Map (RoomEnvironment)
    this.scene = new THREE.Scene();
    const bgHex = options.backgroundColor ?? 0xf8fafc;
    this.scene.background = new THREE.Color(bgHex);

    const pmremGenerator = new THREE.PMREMGenerator(this.renderer);
    this.envRT = pmremGenerator.fromScene(new RoomEnvironment(), 0.04);
    this.scene.environment = this.envRT.texture;
    pmremGenerator.dispose();

    // 3. Balanced 3-Point Studio Lighting Rig
    const hemiLight = new THREE.HemisphereLight(0xf8fbff, 0xe2e8f0, 0.85);
    hemiLight.position.set(0, 10, 0);
    this.scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight(0xfffaf0, 1.35);
    keyLight.position.set(4, 6, 5);
    if (!this.isSoftwareGl) {
      keyLight.castShadow = true;
      keyLight.shadow.mapSize.set(1024, 1024);
      keyLight.shadow.camera.near = 0.5;
      keyLight.shadow.camera.far = 20;
      keyLight.shadow.camera.left = -2.5;
      keyLight.shadow.camera.right = 2.5;
      keyLight.shadow.camera.top = 2.5;
      keyLight.shadow.camera.bottom = -2.5;
      keyLight.shadow.bias = -0.0005;
      keyLight.shadow.normalBias = 0.02;
    }
    this.scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xeef6ff, 0.55);
    fillLight.position.set(-4, 3, 4);
    this.scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xffffff, 0.45);
    rimLight.position.set(0, 4, -5);
    this.scene.add(rimLight);

    // Soft radial contact shadow disc beneath product (prevents floating look)
    const shadowTex = this.createContactShadowTexture();
    const shadowPlane = new THREE.Mesh(
      new THREE.PlaneGeometry(2.6, 2.6),
      new THREE.MeshBasicMaterial({
        map: shadowTex,
        transparent: true,
        opacity: 0.34,
        depthWrite: false,
      })
    );
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.position.y = -0.005;
    shadowPlane.name = '__buyora_contact_shadow__';
    this.scene.add(shadowPlane);

    // 4. Camera
    this.camera = new THREE.PerspectiveCamera(40, width / height, 0.05, 100);
    this.camera.position.copy(this.defaultCameraPos);

    // 5. OrbitControls — 100% User-Controlled (NO auto-rotation!)
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.autoRotate = false;
    this.controls.enableRotate = true;
    this.controls.enableZoom = true;
    this.controls.enablePan = false;
    this.controls.rotateSpeed = 0.85;
    this.controls.zoomSpeed = 0.9;
    this.controls.minDistance = 0.8;
    this.controls.maxDistance = 8.0;
    this.controls.minPolarAngle = 0.05;
    this.controls.maxPolarAngle = Math.PI - 0.05; // Full 360 horizontal + all vertical inspection angles
    this.controls.enableDamping = !this.isSoftwareGl;
    this.controls.dampingFactor = 0.07;

    this.controls.addEventListener('start', () => {
      this.renderer.domElement.style.cursor = 'grabbing';
      this.requestRender();
    });
    this.controls.addEventListener('end', () => {
      this.renderer.domElement.style.cursor = 'grab';
      if (this.controls.enableDamping) {
        this.dampingFramesLeft = 24;
      }
      this.requestRender();
    });
    this.controls.addEventListener('change', () => {
      this.requestRender();
    });

    // 6. Responsive ResizeObserver
    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(this.container);

    // 7. Load GLB Model via GLTFLoader
    this.loadModel(options);
    this.requestRender();
  }

  private createContactShadowTexture(): THREE.CanvasTexture {
    const size = 256;
    const canvas = document.createElement('canvas');
    canvas.width = size;
    canvas.height = size;
    const ctx = canvas.getContext('2d');
    if (ctx) {
      const grad = ctx.createRadialGradient(
        size / 2,
        size / 2,
        size * 0.05,
        size / 2,
        size / 2,
        size * 0.48
      );
      grad.addColorStop(0, 'rgba(15, 23, 42, 0.55)');
      grad.addColorStop(0.55, 'rgba(15, 23, 42, 0.18)');
      grad.addColorStop(1, 'rgba(15, 23, 42, 0)');
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, size, size);
    }
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    return tex;
  }

  private afterDraw(cb: () => void): void {
    const gl = this.renderer.getContext() as WebGL2RenderingContext;
    if (!gl || typeof gl.fenceSync !== 'function') {
      this.frameId = window.setTimeout(cb, 80);
      return;
    }
    const sync = gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE, 0);
    gl.flush();
    const poll = () => {
      if (this.disposed) return;
      const state = sync && gl.getSyncParameter(sync, gl.SYNC_STATUS);
      if (state === gl.UNSIGNALED) {
        this.frameId = window.setTimeout(poll, 5);
      } else {
        if (sync) gl.deleteSync(sync);
        this.frameId = window.setTimeout(cb, 80);
      }
    };
    this.frameId = window.setTimeout(poll, 5);
  }

  public requestRender(): void {
    if (this.disposed) return;
    if (this.renderBusy) {
      this.renderDirty = true;
      return;
    }
    this.renderBusy = true;
    this.frameId = requestAnimationFrame(() => {
      if (this.disposed) return;
      this.renderDirty = false;
      this.controls.update();
      this.renderer.render(this.scene, this.camera);

      const done = () => {
        if (this.disposed) return;
        this.renderBusy = false;
        if (this.dampingFramesLeft > 0) {
          this.dampingFramesLeft -= 1;
          this.renderDirty = true;
        }
        if (this.renderDirty) {
          this.requestRender();
        }
      };

      if (this.isSoftwareGl) {
        this.afterDraw(done);
      } else {
        done();
      }
    });
  }

  private loadModel(options: Buyora3DViewerOptions): void {
    if (options.onLoadStart) options.onLoadStart();

    const loader = new GLTFLoader();
    loader.load(
      options.glbUrl,
      (gltf) => {
        if (this.disposed) return;
        const root = gltf.scene;
        const wrapper = new THREE.Group();
        wrapper.add(root);

        // Configure shadows and PBR texture sharpness
        const maxAniso = this.renderer.capabilities.getMaxAnisotropy();
        root.traverse((child) => {
          const mesh = child as THREE.Mesh;
          if (mesh.isMesh) {
            mesh.castShadow = !this.isSoftwareGl;
            mesh.receiveShadow = !this.isSoftwareGl;
            const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
            for (const m of mats) {
              const std = m as THREE.MeshStandardMaterial;
              if (std && std.map) {
                std.map.anisotropy = Math.min(8, maxAniso);
              }
            }
          }
        });

        // Auto-normalize size and ground bottom flush on y = 0
        const box = new THREE.Box3().setFromObject(root);
        const size = new THREE.Vector3();
        const center = new THREE.Vector3();
        box.getSize(size);
        box.getCenter(center);

        const maxDim = Math.max(size.x, size.y, size.z) || 1;
        const targetExtent = 1.85;
        const scale = targetExtent / maxDim;
        root.scale.setScalar(scale);

        // Recompute scaled bounds to center X/Z and place bottom at y = 0
        const scaledBox = new THREE.Box3().setFromObject(root);
        const scaledCenter = new THREE.Vector3();
        const scaledSize = new THREE.Vector3();
        scaledBox.getCenter(scaledCenter);
        scaledBox.getSize(scaledSize);

        root.position.x -= scaledCenter.x;
        root.position.z -= scaledCenter.z;
        root.position.y -= scaledBox.min.y;

        this.modelGroup = wrapper;
        this.scene.add(wrapper);

        // Frame camera comfortably around vertical midpoint
        const midY = scaledSize.y * 0.5;
        const radius = Math.max(scaledSize.x, scaledSize.y, scaledSize.z) * 0.55;
        const fovRad = THREE.MathUtils.degToRad(this.camera.fov);
        const dist = Math.max(1.8, (radius / Math.sin(fovRad / 2)) * 1.15);

        this.defaultTarget.set(0, midY, 0);
        this.defaultCameraPos.set(dist * 0.35, midY + dist * 0.25, dist * 0.92);

        this.camera.position.copy(this.defaultCameraPos);
        this.controls.target.copy(this.defaultTarget);
        this.controls.minDistance = Math.max(0.65, radius * 0.9);
        this.controls.maxDistance = Math.max(6.0, dist * 2.8);
        this.controls.update();

        // Scale contact shadow proportionally to model footprint
        const shadowMesh = this.scene.getObjectByName('__buyora_contact_shadow__');
        if (shadowMesh) {
          const footprint = Math.max(scaledSize.x, scaledSize.z, 0.8) * 1.45;
          shadowMesh.scale.set(footprint / 2.6, footprint / 2.6, 1);
        }

        if (!this.isSoftwareGl) {
          this.renderer.compile(this.scene, this.camera);
        }

        this.requestRender();
        if (options.onLoadSuccess) options.onLoadSuccess();
      },
      (xhr) => {
        if (this.disposed) return;
        if (options.onProgress && xhr.total > 0) {
          const pct = Math.min(99, Math.round((xhr.loaded / xhr.total) * 100));
          options.onProgress(pct);
        }
      },
      (err) => {
        if (this.disposed) return;
        const msg = err instanceof Error ? err.message : 'Unable to load 3D GLB model.';
        if (options.onLoadError) options.onLoadError(msg);
      }
    );
  }

  public zoomIn(): void {
    if (this.disposed) return;
    this.zoomByFactor(0.82);
  }

  public zoomOut(): void {
    if (this.disposed) return;
    this.zoomByFactor(1.22);
  }

  private zoomByFactor(factor: number): void {
    this._offset.copy(this.camera.position).sub(this.controls.target);
    const currentDist = this._offset.length();
    const nextDist = THREE.MathUtils.clamp(
      currentDist * factor,
      this.controls.minDistance,
      this.controls.maxDistance
    );
    this._offset.setLength(nextDist);
    this.camera.position.copy(this.controls.target).add(this._offset);
    this.controls.update();
    this.requestRender();
  }

  public resetView(): void {
    if (this.disposed) return;
    this.camera.position.copy(this.defaultCameraPos);
    this.controls.target.copy(this.defaultTarget);
    this.controls.update();
    this.requestRender();
  }

  public handleResize(): void {
    if (this.disposed) return;
    const width = Math.max(240, this.container.clientWidth || 640);
    const height = Math.max(240, this.container.clientHeight || 420);
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(width, height, false);
    this.requestRender();
  }

  public dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    cancelAnimationFrame(this.frameId);
    window.clearTimeout(this.frameId);

    if (this.resizeObserver) {
      this.resizeObserver.disconnect();
      this.resizeObserver = null;
    }

    this.controls.dispose();

    this.scene.traverse((obj) => {
      const mesh = obj as THREE.Mesh;
      if (mesh.isMesh) {
        if (mesh.geometry) mesh.geometry.dispose();
        const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
        for (const mat of mats) {
          if (!mat) continue;
          const anyMat = mat as unknown as Record<string, unknown>;
          for (const key of Object.keys(anyMat)) {
            const val = anyMat[key] as { isTexture?: boolean; dispose?: () => void } | null;
            if (val && val.isTexture && typeof val.dispose === 'function') {
              val.dispose();
            }
          }
          mat.dispose();
        }
      }
    });

    if (this.envRT) {
      this.envRT.dispose();
      this.envRT = null;
    }

    this.renderer.dispose();
    if (this.renderer.domElement.parentNode === this.container) {
      this.container.removeChild(this.renderer.domElement);
    }
  }
}

export function mountBuyora3DViewer(options: Buyora3DViewerOptions): Buyora3DViewerInstance {
  return new Buyora3DViewerInstance(options);
}

// Expose cleanly on window for Django templates
declare global {
  interface Window {
    Buyora3DViewer?: {
      mount: (options: Buyora3DViewerOptions) => Buyora3DViewerInstance;
    };
  }
}

window.Buyora3DViewer = {
  mount: mountBuyora3DViewer,
};
