# Yi Railway Slope Patch

给 `yi_railway` 和 yi 系列车辆补上高架铁路（Space Age）坡道用的倾斜贴图。
这些 mod 只提供平面贴图，上了坡道车体不会跟着倾斜；本补丁给每辆车生成
`sloped` 贴图表并挂上去。

## 依赖

- Factorio 2.1
- Space Age（可选）
- `yi_railway >= 1.4.0`（可选）

## 安装

把整个文件夹放进 Factorio 的 `mods` 目录，名字保持 `yi-slope-patch_<版本号>`。

## 贴图怎么来的

`make_sloped.py` 读取一份 data.raw 转储，把每辆车已有的平面帧在图像空间里变形，
写出坡道贴图表和 `sloped_table.lua`：

```
python make_sloped.py <data-raw-dump.json>
```

转储可以用 `Factorio.exe --dump-data` 生成。

东西向用图像平面内的真旋转（保持斜长方形），南北向用纵向缩放。

## 已知限制

变形是近似的——源 mod 只有 2D 贴图表，真实的 3D 旋转做不出来。

## 许可

CC BY-NC-SA 4.0，见 [LICENSE](LICENSE)。
